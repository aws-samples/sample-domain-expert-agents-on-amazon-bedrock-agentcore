"""The synthesized templates hold what docs/architecture/host.md 3 and 4 and docs/guides/deploy.md say: the app client's only
auth flows are password sign-in and refresh; no unconditioned "Principal": "*" but CDK's TLS-only deny; Block
Public Access on; deletion protection and retention on every store. Synthesized in process; no AWS account."""

import json
import sys
from pathlib import Path

import aws_cdk as cdk
import pytest
from aws_cdk.assertions import Template

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from stacks import DataStack, RuntimeStack  # noqa: E402


@pytest.fixture(scope="module")
def templates():
    app = cdk.App(context={"@aws-cdk/aws-s3:serverAccessLogsUseBucketPolicy": True})
    data = DataStack(app, "Data")
    runtime = RuntimeStack(
        app,
        "Runtime",
        data=data,
        inference_profile="example.provider.model-v1",
        foundation_model="provider.model-v1",
        model_regions=["eu-central-1"],
    )
    return Template.from_stack(data).to_json(), Template.from_stack(runtime).to_json()


def resources(template, kind):
    return {k: r for k, r in template["Resources"].items() if r["Type"] == kind}


def test_the_app_client_allows_password_sign_in_and_refresh_and_nothing_else(templates):
    data, _ = templates
    (client,) = resources(data, "AWS::Cognito::UserPoolClient").values()
    props = client["Properties"]
    assert sorted(props["ExplicitAuthFlows"]) == ["ALLOW_REFRESH_TOKEN_AUTH", "ALLOW_USER_PASSWORD_AUTH"]
    assert props.get("GenerateSecret") in (None, False)  # a public client: no secret
    assert props["PreventUserExistenceErrors"] == "ENABLED"
    assert props["EnableTokenRevocation"] is True
    assert props.get("AllowedOAuthFlowsUserPoolClient") in (None, False) and "AllowedOAuthFlows" not in props
    assert (props["AccessTokenValidity"], props["IdTokenValidity"], props["RefreshTokenValidity"]) == (15, 15, 720)
    assert props["TokenValidityUnits"] == {"AccessToken": "minutes", "IdToken": "minutes", "RefreshToken": "minutes"}


def test_the_pool_admits_admin_created_users_only_under_its_password_policy(templates):
    data, _ = templates
    (pool,) = resources(data, "AWS::Cognito::UserPool").values()
    props = pool["Properties"]
    assert props["AdminCreateUserConfig"]["AllowAdminCreateUserOnly"] is True
    policy = props["Policies"]["PasswordPolicy"]
    assert policy["MinimumLength"] == 14 and all(
        policy[k] for k in ("RequireLowercase", "RequireUppercase", "RequireNumbers", "RequireSymbols")
    )
    assert props["DeletionProtection"] == "ACTIVE" and pool["DeletionPolicy"] == "Retain"
    assert not resources(data, "AWS::Cognito::UserPoolDomain")  # no hosted UI


def principal_star(statement):
    principal = statement.get("Principal")
    return principal == "*" or (isinstance(principal, dict) and principal.get("AWS") == "*")


def test_no_unconditioned_principal_star_but_the_tls_only_deny(templates):
    for template in templates:
        for resource in template["Resources"].values():
            props = resource.get("Properties", {})
            for doc in (props.get("PolicyDocument"), props.get("KeyPolicy"), props.get("AssumeRolePolicyDocument")):
                for statement in (doc or {}).get("Statement", []):
                    if principal_star(statement):
                        assert statement["Effect"] == "Deny"
                        assert statement["Condition"] == {"Bool": {"aws:SecureTransport": "false"}}


def test_every_bucket_blocks_public_access_and_every_store_is_kept(templates):
    data, _ = templates
    buckets = resources(data, "AWS::S3::Bucket")
    assert len(buckets) == 2
    for bucket in buckets.values():
        assert bucket["Properties"]["PublicAccessBlockConfiguration"] == {
            "BlockPublicAcls": True,
            "BlockPublicPolicy": True,
            "IgnorePublicAcls": True,
            "RestrictPublicBuckets": True,
        }
        assert bucket["DeletionPolicy"] == "Retain"
    for table in resources(data, "AWS::DynamoDB::Table").values():
        assert table["Properties"]["DeletionProtectionEnabled"] is True and table["DeletionPolicy"] == "Retain"
        assert table["Properties"]["PointInTimeRecoverySpecification"] == {"PointInTimeRecoveryEnabled": True}
    for kind in ("AWS::KMS::Key", "AWS::ECR::Repository"):
        assert all(r["DeletionPolicy"] == "Retain" for r in resources(data, kind).values())


def test_the_runtime_takes_the_pools_tokens_for_its_one_client_and_forwards_only_authorization(templates):
    _, runtime = templates
    (agent,) = resources(runtime, "AWS::BedrockAgentCore::Runtime").values()
    props = agent["Properties"]
    jwt = props["AuthorizerConfiguration"]["CustomJWTAuthorizer"]
    assert len(jwt["AllowedClients"]) == 1 and "DiscoveryUrl" in jwt
    (claim,) = jwt["CustomClaims"]  # access tokens only, at the runtime as at the host
    assert claim["InboundTokenClaimName"] == "token_use" and claim["InboundTokenClaimValueType"] == "STRING"
    assert claim["AuthorizingClaimMatchValue"] == {
        "ClaimMatchOperator": "EQUALS",
        "ClaimMatchValue": {"MatchValueString": "access"},
    }
    assert props["RequestHeaderConfiguration"] == {"RequestHeaderAllowlist": ["Authorization"]}
    assert props["NetworkConfiguration"] == {"NetworkMode": "PUBLIC"}
    assert props["PlatformVersion"] == "V2"  # set, so the platform's behaviour cannot drift with its default


def test_the_execution_role_holds_only_the_listed_actions(templates):
    _, runtime = templates
    actions = set()
    for policy in resources(runtime, "AWS::IAM::Policy").values():
        for statement in policy["Properties"]["PolicyDocument"]["Statement"]:
            assert statement["Effect"] == "Allow"
            found = statement["Action"]
            actions |= set(found if isinstance(found, list) else [found])
    # the host's own, and what aws-cdk-lib's Runtime construct grants by default (docs/guides/deploy.md lists them)
    assert actions == {
        "ecr:BatchCheckLayerAvailability",
        "ecr:BatchGetImage",
        "ecr:GetDownloadUrlForLayer",
        "ecr:GetAuthorizationToken",
        "xray:GetSamplingRules",
        "xray:GetSamplingTargets",
        "xray:PutTelemetryRecords",
        "xray:PutTraceSegments",
        "cloudwatch:PutMetricData",
        "bedrock-agentcore:GetWorkloadAccessToken",
        "bedrock-agentcore:GetWorkloadAccessTokenForJWT",
        "bedrock-agentcore:GetWorkloadAccessTokenForUserId",
        "logs:DescribeLogGroups",
        "bedrock:InvokeModel",
        "bedrock:InvokeModelWithResponseStream",
        "dynamodb:GetItem",
        "dynamodb:Query",
        "dynamodb:PutItem",
        "dynamodb:UpdateItem",
        "s3:GetObject",
        "s3:PutObject",
        "kms:Decrypt",
        "kms:Encrypt",
        "kms:GenerateDataKey",
        "kms:DescribeKey",
        "logs:CreateLogGroup",
        "logs:CreateLogStream",
        "logs:PutLogEvents",
        "logs:DescribeLogStreams",
    }


def test_the_host_grants_only_its_own_and_the_construct_the_rest(templates):
    """The host's policy holds only what the host itself calls; everything else the role holds is the construct's."""
    _, runtime = templates
    own = [p for k, p in resources(runtime, "AWS::IAM::Policy").items() if k.startswith("ExecutionPolicy")]
    (policy,) = own
    sids = {statement["Sid"] for statement in policy["Properties"]["PolicyDocument"]["Statement"]}
    assert sids == {
        "InvokeThePinnedModel",
        "CaseTableReadAndConditionalWrite",
        "DirectoryReadOnly",
        "LargeLinesUnderTheCasePrefix",
        "TheStoreKeyThroughItsServices",
    }


def test_the_model_is_invoked_whole_or_streamed_and_only_the_pinned_one(templates):
    """ConverseStream needs its own action: the host is granted it on exactly the resources of InvokeModel."""
    _, runtime = templates
    (policy,) = [p for k, p in resources(runtime, "AWS::IAM::Policy").items() if k.startswith("ExecutionPolicy")]
    (model,) = [s for s in policy["Properties"]["PolicyDocument"]["Statement"] if s["Sid"] == "InvokeThePinnedModel"]
    assert sorted(model["Action"]) == ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"]
    texts = [json.dumps(r) for r in model["Resource"]]
    assert texts and all("inference-profile/" in r or "foundation-model/" in r for r in texts)
    assert not any("*" in r for r in texts)


def test_the_image_is_the_repositorys_dockerfile_built_as_a_cdk_asset_for_arm64(templates):
    _, runtime = templates
    (agent,) = resources(runtime, "AWS::BedrockAgentCore::Runtime").values()
    uri = json.dumps(agent["Properties"]["AgentRuntimeArtifact"]["ContainerConfiguration"]["ContainerUri"])
    assert "container-assets" in uri  # the CDK bootstrap's asset repository: cdk deploy builds and publishes it
    assert agent["Properties"]["LifecycleConfiguration"] == {"IdleRuntimeSessionTimeout": 900, "MaxLifetime": 28800}
    assert agent["Properties"]["ProtocolConfiguration"] == "HTTP"
