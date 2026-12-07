"""The service host's resources (docs/architecture/host.md, 3 and 4), in two stacks.

`WorkflowKernelData` holds what lasts: the store's KMS key, the user pool and its one app client, the case and
directory tables, the bucket for large lines (and its access-log bucket), and the private image repository. Every
store keeps its data when the stack is removed, and the pool, the tables and the key carry deletion protection.

`WorkflowKernelRuntime` holds the AgentCore runtime and its execution role. It is deployed after the image is pushed,
since the runtime names an immutable image tag.

No resource policy or bucket policy grants an unconditioned "Principal": "*"; the only statement with one is CDK's
TLS-only deny on each bucket. Each cdk-nag suppression carries its reason.
"""

from __future__ import annotations

from pathlib import Path

from aws_cdk import Acknowledgment, Aws, CfnOutput, Duration, RemovalPolicy, Stack, Validations
from aws_cdk import aws_bedrockagentcore as agentcore
from aws_cdk import aws_cognito as cognito
from aws_cdk import aws_dynamodb as dynamodb
from aws_cdk import aws_ecr as ecr
from aws_cdk import aws_ecr_assets as ecr_assets
from aws_cdk import aws_iam as iam
from aws_cdk import aws_kms as kms
from aws_cdk import aws_s3 as s3
from constructs import Construct

#: The repository's root: the image's build context, with its Dockerfile and .dockerignore.
REPOSITORY = Path(__file__).resolve().parents[1]
#: The group whose members may open a case (host design 3).
OPENERS = "case-openers"
#: Where the host keeps lines too large for an item, in the bucket.
CASE_PREFIX = "cases/"


def acknowledge(construct: Construct, rule: str, reason: str) -> None:
    """A cdk-nag finding acknowledged on one construct, with its written reason."""
    Validations.of(construct).acknowledge(Acknowledgment(id=rule, reason=reason))


class DataStack(Stack):
    def __init__(self, scope: Construct, id: str, **kwargs):
        super().__init__(scope, id, **kwargs)

        self.key = kms.Key(
            self,
            "StoreKey",
            description="workflow-kernel: the case store, the large-line bucket and the image repository",
            enable_key_rotation=True,
            removal_policy=RemovalPolicy.RETAIN,
        )

        # ------------------------------------------------------------ the user pool (host design 3)
        self.pool = cognito.UserPool(
            self,
            "Pool",
            self_sign_up_enabled=False,  # admin-created users only
            sign_in_aliases=cognito.SignInAliases(username=True),
            password_policy=cognito.PasswordPolicy(
                min_length=14, require_lowercase=True, require_uppercase=True, require_digits=True, require_symbols=True
            ),
            mfa=cognito.Mfa.OPTIONAL,
            mfa_second_factor=cognito.MfaSecondFactor(otp=True, sms=False),
            account_recovery=cognito.AccountRecovery.NONE,  # an operator resets a user; no self-service channel
            feature_plan=cognito.FeaturePlan.ESSENTIALS,
            deletion_protection=True,
            removal_policy=RemovalPolicy.RETAIN,
        )
        self.client = self.pool.add_client(
            "Client",
            generate_secret=False,  # a public client: the terminal client holds no secret
            # password sign-in and refresh only (docs/architecture/host.md 3, 7): no SRP, no admin, custom or choice-based flow
            auth_flows=cognito.AuthFlow(user_password=True),
            disable_o_auth=True,  # no hosted UI, no domain, no OAuth flows
            access_token_validity=Duration.minutes(15),
            id_token_validity=Duration.minutes(15),
            refresh_token_validity=Duration.hours(12),
            enable_token_revocation=True,
            prevent_user_existence_errors=True,
            supported_identity_providers=[cognito.UserPoolClientIdentityProvider.COGNITO],
        )
        cognito.CfnUserPoolGroup(
            self,
            "Openers",
            user_pool_id=self.pool.user_pool_id,
            group_name=OPENERS,
            description="members who may open a case",
        )

        # ------------------------------------------------------------ the tables (host design 3, 6)
        def table(name: str, partition: str, sort: str | None = None) -> dynamodb.Table:
            return dynamodb.Table(
                self,
                name,
                partition_key=dynamodb.Attribute(name=partition, type=dynamodb.AttributeType.STRING),
                sort_key=dynamodb.Attribute(name=sort, type=dynamodb.AttributeType.NUMBER) if sort else None,
                billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
                encryption=dynamodb.TableEncryption.CUSTOMER_MANAGED,
                encryption_key=self.key,
                point_in_time_recovery_specification=dynamodb.PointInTimeRecoverySpecification(
                    point_in_time_recovery_enabled=True
                ),
                deletion_protection=True,
                removal_policy=RemovalPolicy.RETAIN,
            )

        self.cases = table("Cases", "case", "seq")  # one item per journal line; seq 0 is the case's lock
        self.directory = table("Directory", "sub")  # sub -> member id, written by the provisioning tool only

        # ------------------------------------------------------------ the bucket for large lines
        logs = s3.Bucket(
            self,
            "AccessLogs",
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            encryption=s3.BucketEncryption.S3_MANAGED,  # server access logs cannot be written with SSE-KMS
            enforce_ssl=True,
            versioned=True,
            object_ownership=s3.ObjectOwnership.BUCKET_OWNER_ENFORCED,
            removal_policy=RemovalPolicy.RETAIN,
        )
        self.bucket = s3.Bucket(
            self,
            "Lines",
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            encryption=s3.BucketEncryption.KMS,
            encryption_key=self.key,
            bucket_key_enabled=True,
            enforce_ssl=True,
            versioned=True,
            object_ownership=s3.ObjectOwnership.BUCKET_OWNER_ENFORCED,
            server_access_logs_bucket=logs,
            server_access_logs_prefix="lines/",
            removal_policy=RemovalPolicy.RETAIN,
        )

        # ------------------------------------------------------------ the image repository
        self.repository = ecr.Repository(
            self,
            "Images",
            image_scan_on_push=True,
            image_tag_mutability=ecr.TagMutability.IMMUTABLE,
            encryption=ecr.RepositoryEncryption.KMS,
            encryption_key=self.key,
            removal_policy=RemovalPolicy.RETAIN,
        )

        acknowledge(
            self.pool,
            "AwsSolutions-COG2",
            "MFA (TOTP) is optional for the demo, as decided in docs/architecture/host.md 11; docs/guides/deploy.md "
            "recommends required MFA for any real deployment.",
        )
        plus = (
            "Threat protection needs the Plus feature plan, a cost the demo does not take; docs/guides/deploy.md "
            "recommends it, with required MFA, for any real deployment. Users are admin-created, self sign-up is off, "
            "password sign-in is the only sign-in flow and the password policy asks 14 characters of every class."
        )
        acknowledge(self.pool, "AwsSolutions-COG8", plus)

        # The runtime no longer pulls from this repository (its image is a CDK asset now), so nothing imports these two
        # exports; they are kept, so that this stack can deploy before the runtime's stops importing them. Whether the
        # repository stays at all is open (docs/guides/deploy.md, "The L2 migration").
        self.export_value(self.repository.repository_arn)
        self.export_value(self.repository.repository_name)

        for name, value in (
            ("PoolId", self.pool.user_pool_id),
            ("ClientId", self.client.user_pool_client_id),
            ("CaseTable", self.cases.table_name),
            ("DirectoryTable", self.directory.table_name),
            ("Bucket", self.bucket.bucket_name),
            ("KeyArn", self.key.key_arn),
            ("Repository", self.repository.repository_uri),
        ):
            CfnOutput(self, name, value=value)


class RuntimeStack(Stack):
    def __init__(
        self,
        scope: Construct,
        id: str,
        *,
        data: DataStack,
        inference_profile: str,
        foundation_model: str,
        model_regions: list[str],
        **kwargs,
    ):
        super().__init__(scope, id, **kwargs)
        account, region, partition = Aws.ACCOUNT_ID, Aws.REGION, Aws.PARTITION

        # ------------------------------------------------------------ the execution role (host design 4)
        role = iam.Role(
            self,
            "ExecutionRole",
            description="workflow-kernel host: its image, its model, its tables, bucket prefix and key, its logs",
            assumed_by=iam.ServicePrincipal(
                "bedrock-agentcore.amazonaws.com",
                conditions={
                    "StringEquals": {"aws:SourceAccount": account},
                    "ArnLike": {"aws:SourceArn": f"arn:{partition}:bedrock-agentcore:{region}:{account}:*"},
                },
            ),
        )
        policy = iam.Policy(self, "ExecutionPolicy", roles=[role])
        policy.add_statements(
            iam.PolicyStatement(
                sid="InvokeThePinnedModel",
                # Converse, and ConverseStream for a streamed act: the same model, nothing broader
                actions=["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"],
                resources=[
                    f"arn:{partition}:bedrock:{region}:{account}:inference-profile/{inference_profile}",
                    *(f"arn:{partition}:bedrock:{r}::foundation-model/{foundation_model}" for r in model_regions),
                ],
            ),
            iam.PolicyStatement(
                sid="CaseTableReadAndConditionalWrite",
                actions=["dynamodb:GetItem", "dynamodb:Query", "dynamodb:PutItem", "dynamodb:UpdateItem"],
                resources=[data.cases.table_arn],
            ),
            iam.PolicyStatement(
                sid="DirectoryReadOnly", actions=["dynamodb:GetItem"], resources=[data.directory.table_arn]
            ),
            iam.PolicyStatement(
                sid="LargeLinesUnderTheCasePrefix",
                actions=["s3:GetObject", "s3:PutObject"],
                resources=[data.bucket.arn_for_objects(f"{CASE_PREFIX}*")],
            ),
            iam.PolicyStatement(
                sid="TheStoreKeyThroughItsServices",
                actions=["kms:Decrypt", "kms:Encrypt", "kms:GenerateDataKey", "kms:DescribeKey"],
                resources=[data.key.key_arn],
                conditions={
                    "StringEquals": {
                        "kms:ViaService": [f"dynamodb.{region}.amazonaws.com", f"s3.{region}.amazonaws.com"]
                    }
                },
            ),
        )
        acknowledge(
            policy,
            f"AwsSolutions-IAM5[Resource::{data.stack_name}:ExportsOutputFnGetAttLines0CB763DAArnC7B68159/{CASE_PREFIX}*]",
            "Objects under the case prefix only: one per large line, named by case and seq at write time.",
        )

        # ------------------------------------------------------------ the runtime (host design 1, 3), the L2 construct
        runtime = agentcore.Runtime(
            self,
            "HostRuntime",
            runtime_name="workflow_kernel_host",
            description="workflow-kernel: the kernel behind one entrypoint, one member act per call",
            # the image, built by `cdk deploy` from the repository's Dockerfile and published as a CDK asset
            agent_runtime_artifact=agentcore.AgentRuntimeArtifact.from_asset(
                str(REPOSITORY), platform=ecr_assets.Platform.LINUX_ARM64
            ),
            execution_role=role,
            # the pool's issuer and its one client, as the construct checks them, and its access tokens only (the
            # host checks token_use again itself)
            authorizer_configuration=agentcore.RuntimeAuthorizerConfiguration.using_cognito(
                data.pool,
                [data.client],
                custom_claims=[agentcore.RuntimeCustomClaim.with_string_value("token_use", "access")],
            ),
            network_configuration=agentcore.RuntimeNetworkConfiguration.using_public_network(),
            # V2, set explicitly: its session pinning and snapshots are what the host is built for (host design 1, 8)
            platform_version=agentcore.PlatformVersion.V2,
            protocol_configuration=agentcore.ProtocolType.HTTP,
            request_header_configuration=agentcore.RequestHeaderConfiguration(allowlisted_headers=["Authorization"]),
            lifecycle_configuration=agentcore.LifecycleConfiguration(
                idle_runtime_session_timeout=Duration.minutes(15), max_lifetime=Duration.hours(8)
            ),
            environment_variables={
                "WORKFLOW_KERNEL_REGION": region,
                "WORKFLOW_KERNEL_POOL_ID": data.pool.user_pool_id,
                "WORKFLOW_KERNEL_CLIENT_ID": data.client.user_pool_client_id,
                "WORKFLOW_KERNEL_CASE_TABLE": data.cases.table_name,
                "WORKFLOW_KERNEL_DIRECTORY_TABLE": data.directory.table_name,
                "WORKFLOW_KERNEL_BUCKET": data.bucket.bucket_name,
                "WORKFLOW_KERNEL_KEY": data.key.key_arn,
                "WORKFLOW_KERNEL_MODEL": inference_profile,
            },
        )
        # The deployed runtime keeps its logical id, so the migration updates it in place: a new one under the same
        # runtime name would collide with the old while CloudFormation replaces it.
        runtime.node.default_child.override_logical_id("Runtime")
        # What the construct grants the execution role by default, whatever its options (tracing on or off): its log
        # groups, X-Ray, CloudWatch metrics, workload-identity tokens, and the pull of its image asset. Each wildcard is
        # the construct's own; docs/guides/deploy.md lists them.
        l2 = "granted to the execution role by aws-cdk-lib's AgentCore Runtime construct by default"
        for finding, reason in (
            (
                "Resource::*",
                f"X-Ray, CloudWatch PutMetricData and ecr:GetAuthorizationToken, {l2}; none has a resource form.",
            ),
            (
                "Resource::arn:<AWS::Partition>:logs:<AWS::Region>:<AWS::AccountId>:log-group:*",
                f"logs:DescribeLogGroups, {l2}; it lists log groups and has no narrower resource.",
            ),
            (
                "Resource::arn:<AWS::Partition>:logs:<AWS::Region>:<AWS::AccountId>:log-group:"
                "/aws/bedrock-agentcore/runtimes/*",
                f"The runtimes' own log groups, {l2}.",
            ),
            (
                "Resource::arn:<AWS::Partition>:logs:<AWS::Region>:<AWS::AccountId>:log-group:"
                "/aws/bedrock-agentcore/runtimes/*:log-stream:*",
                f"The streams of those log groups, {l2}.",
            ),
            (
                "Resource::arn:<AWS::Partition>:bedrock-agentcore:<AWS::Region>:<AWS::AccountId>:"
                "workload-identity-directory/default/workload-identity/*",
                f"Workload-identity access tokens, {l2}.",
            ),
        ):
            acknowledge(role, f"AwsSolutions-IAM5[{finding}]", reason)
        runtime.node.add_dependency(policy)
        CfnOutput(self, "RuntimeArn", value=runtime.agent_runtime_arn)
        CfnOutput(self, "ExecutionRoleArn", value=role.role_arn)
