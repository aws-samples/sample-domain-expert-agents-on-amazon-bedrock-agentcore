# Deployment architecture

What a deployment is made of, and how a person's identity reaches a case. The operator's procedure, step by step,
with every setting, is [Deploy](../guides/deploy.md).

```mermaid no-run
flowchart LR
  user([Member]) -->|sign-in, password flow| cognito[Amazon Cognito<br/>user pool, one app client]
  user -->|HTTPS, access token| runtime[AgentCore Runtime<br/>JWT authorizer, V2 microVM]
  runtime --> host[Service host container<br/>image from the CDK bootstrap's repository]
  host -->|InvokeModel, streamed| bedrock[Amazon Bedrock<br/>the pinned model]
  host -->|journal, one item per event| cases[(DynamoDB<br/>case table)]
  host -->|read only| directory[(DynamoDB<br/>directory table)]
  host -->|large lines, case prefix| bucket[(S3 bucket)]
  host -.-> kms[KMS key]
  cases -.-> kms
  bucket -.-> kms
  operator([Operator]) -->|provision| cognito
  operator -->|provision| directory
```

| Resource | Holds | Stack |
|---|---|---|
| Cognito user pool and its one app client | the people, their groups, their sign-in | `WorkflowKernelData` |
| DynamoDB case table | every case's journal, append-only, with point-in-time recovery | `WorkflowKernelData` |
| DynamoDB directory table | each pool user's member id; the host may only read it | `WorkflowKernelData` |
| S3 bucket (and its access-log bucket) | journal lines too large for an item; Block Public Access on | `WorkflowKernelData` |
| KMS key | encrypts the stores; rotation on | `WorkflowKernelData` |
| AgentCore runtime and its execution role | the host, and the permissions [What the app defines](#what-the-app-defines) lists | `WorkflowKernelRuntime` |
| ECR (the CDK bootstrap's container repository) | the host's image, built for ARM64 by `cdk deploy` | the CDK bootstrap |
| ECR repository of the data stack | nothing: `cdk deploy` publishes the image to the CDK bootstrap's repository, so this one stays empty, and it is retained on removal | `WorkflowKernelData` |

## The identity model

```mermaid no-run
flowchart LR
  person([Person]) --> pooluser[Pool user<br/>signs in, gets an access token]
  pooluser --> sub[Token's sub<br/>verified by runtime and host]
  sub --> member[Member id<br/>from the directory table]
  member --> binding[Binding<br/>to a role, in a case]
  binding --> rights[What the member may do<br/>answer, confirm, approve, decide]
```

- People have no IAM path to the host: they hold only Cognito tokens, and the runtime admits only an access token
  of the pool's one client.
- The host's role can only read the directory (`dynamodb:GetItem` on its table); writing it needs the operator's
  provisioning role, which `tools/provision.py` runs under.
- A member's rights in a case come from the roles the case admin binds them to. Opening a case needs the
  `case-openers` group.

## What the app defines

Two AWS CDK stacks, synthesized with cdk-nag's AWS Solutions checks (`infra/synth.sh`, which reaches no account):

- `WorkflowKernelData`:
  - the store's KMS key (rotation on);
  - the Amazon Cognito user pool and its one public app client (password sign-in and refresh its only auth flows, no
    hosted UI, tokens of 15 minutes and refresh tokens of 12 hours), and the `case-openers` group;
  - the case table and the directory table;
  - the bucket for large journal lines, with its access-log bucket;
  - a private image repository (scan on push, immutable tags, KMS encryption). The runtime does not use it: `cdk
    deploy` publishes the image to the CDK bootstrap's container repository instead.

  Every store is retained when the stack is removed, and the pool, the tables and the key carry deletion protection
  ([Cleaning up](../guides/deploy.md#cleaning-up)). Block Public Access is on for both buckets.
- `WorkflowKernelRuntime`: the AgentCore runtime, aws-cdk-lib's `Runtime` construct, and its execution role.
  - The runtime takes the construct's Cognito authorizer for the pool's one client, which requires access tokens
    (`token_use` = `access`). The `Authorization` header is allowlisted. Platform version V2. Tracing is off
    ([Switching tracing on](../guides/deploy.md#switching-tracing-on)).
  - The image is the repository's `Dockerfile`, built for ARM64 and published by `cdk deploy` as a CDK asset, to the
    CDK bootstrap's container repository (`cdk-hnb659fds-container-assets-<account>-<region>`: scan on push,
    immutable tags, AES256).
  - The execution role may:
    - invoke the pinned model, whole or streamed (`bedrock:InvokeModel` and `bedrock:InvokeModelWithResponseStream`,
      on the pinned profile and its models only);
    - read and conditionally write the case table, and read the directory table (`GetItem` only);
    - read and write the bucket's case prefix;
    - use the store's key, through DynamoDB and S3.
  - The construct adds its own default grants to the role, whatever its options: the pull of its image
    (`ecr:BatchCheckLayerAvailability`, `ecr:BatchGetImage`, `ecr:GetDownloadUrlForLayer` on the asset repository,
    `ecr:GetAuthorizationToken`), the runtime's log groups and streams and `logs:DescribeLogGroups`, X-Ray
    (`GetSamplingRules`, `GetSamplingTargets`, `PutTelemetryRecords`, `PutTraceSegments`),
    `cloudwatch:PutMetricData`, and `bedrock-agentcore:GetWorkloadAccessToken`, `…ForJWT` and `…ForUserId`.

Each cdk-nag finding is either resolved or acknowledged in `infra/stacks.py`, with its reason.

## Network

The runtime runs in the PUBLIC network mode: outbound only, to Amazon Bedrock, Amazon Cognito's key set, DynamoDB
and S3. Requests reach the host through the AgentCore endpoint, behind the CUSTOM_JWT authorizer, and the host
verifies each token again itself. The hardening path is the VPC network mode, with VPC endpoints for each
service the host calls.

## Sign-in

The terminal client signs in with Cognito's password flow (`USER_PASSWORD_AUTH`) through the AWS SDK, with no other
dependency; the app client allows that flow and refresh, nothing else. The trade-off is plain: with this flow the
password travels to Cognito, inside TLS, while SRP never sends it at all. The client reads the password with a no-echo
prompt, holds it for the one call only, and never writes it anywhere; it keeps tokens in memory only. However it
stops, it signs out: the refresh token is revoked at Cognito, and every token is forgotten.

## Data kept

What a deployment stores, where, and for how long:

- **The case journal**: every event of every case, in the case table, one item per event (the case id its partition
  key, the event's sequence number its sort key). It holds members' messages, the text of the documents they bring,
  the agent's replies, claims, questions and answers, calls to systems with their requests and responses, and
  deliveries. Lines too large for an item go to the bucket, under the case's prefix, encrypted with the store's key.
  The journal is append-only: each line is a conditional write, never updated or deleted by the host.
- **The directory**: each pool user's `sub` and the member id they act as, in the directory table.
- **The pool**: each person's user, their group, their password's verifier and their tokens' state, in Amazon Cognito.
- **Backups**: the case table has point-in-time recovery on, which keeps continuous backups for 35 days.
- **Logs**: the runtime's log groups in CloudWatch Logs hold event metadata only (act and event kinds, sequence
  numbers, case and member ids, durations), never a case's content, a model's text or a token. They keep logs until a
  retention period is set on them; set one.
- **After removal**: the tables, the bucket, the key, the pool and the repository are retained when the stacks are
  removed ([Cleaning up](../guides/deploy.md#cleaning-up)).

No act deletes a case. To delete one, delete its items from the case table (a query on its case id, then a batch
delete) and its objects under its prefix in the bucket. Its continuous backups expire with the recovery window.

[Security](security.md) gives the threat model and the checks a deployment must pass.
