# Deploy

This page takes an operator from an empty AWS account to a deployed host, a signed-in member and the checks a
deployment must pass. It then covers its users, what it costs, how to harden it, and how to remove it. What a
deployment is made of, and how a person's identity reaches a case, is in
[Deployment architecture](../architecture/deployment.md); the host's design is [the host](../architecture/host.md).

This is sample code: read the [README's disclaimer](../../README.md) and
[Before production](../../README.md#before-production) first, and use an account and data that are not production.
Nothing in this repository deploys anything: you run every step, with your own credentials, in your own account.

## First deploy

About an hour the first time, most of it waiting for the image build and the stacks.

What it needs:

- **An AWS account and a region** where AgentCore Runtime runs V2 microVMs on ARM64, and where Amazon Cognito and the
  model you choose are available. The AgentCore
  [Supported AWS Regions](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/agentcore-regions.html) table
  lists the first; the examples here use `eu-central-1`.
- **Credentials** for the operator who deploys, with the rights [Operator permissions](#operator-permissions) lists.
- **Python 3.12 and [uv](https://docs.astral.sh/uv/)**, and the AWS CLI to read the stacks' outputs.
- **Node.js 22 or later**, which the AWS CDK CLI requires
  ([AWS CDK prerequisites](https://docs.aws.amazon.com/cdk/v2/guide/prerequisites.html)). The CLI itself is pinned in
  `infra/package.json` and installed with `npm ci`.
- **Docker or Finch, able to build a linux/arm64 image.** On an ARM64 machine that is the default. On an x86_64
  machine the build runs under emulation: Docker Desktop and Finch include it, and on Linux it needs QEMU's binfmt
  support. An emulated build takes several minutes.

Where to run each command: from the repository's root unless the step says `infra/`. Install the operator's tools
there once, with every extra they use at once (`uv sync` installs exactly the extras it is given): `bedrock` for the
preflight, `host` for a local run, `client` for the terminal client.

```sh no-run
uv sync --locked --extra bedrock --extra host --extra client
```

Credentials come from the standard AWS chain. To use a named profile, export `AWS_PROFILE=<profile>` for the AWS CLI
and the CDK, or give `--profile <profile>` to `tools/preflight.py` and `tools/provision.py`.

The procedure, once per account and region:

1. **Choose the model.** The agent calls an inference profile, for example `eu.anthropic.claude-sonnet-5-5`. Read
   what it routes to:

   ```sh no-run
   aws bedrock get-inference-profile --inference-profile-identifier <profile id> --region <region>
   ```

   Each entry of its `models` is a foundation-model ARN, `arn:aws:bedrock:<region>::foundation-model/<model id>`.
   The `<model id>` is the deploy's `foundation_model`. The regions of those ARNs, comma-separated, are its
   `model_regions`: the regions a request may be routed to, each of which the execution role is granted.
2. **Run the Bedrock preflight**, with your credentials, in the target region. Deploy only on `ok`; `not enabled`
   means the account's model access must be granted first.

   ```sh no-run
   uv run python tools/preflight.py --model <profile id> --region <region>
   ```

3. **Install the infrastructure app**, and **bootstrap the CDK** in the account and region, once (a bootstrap already
   there is reused). These commands, and the CDK commands below, run in `infra/`, with the CDK CLI that `npm ci`
   installs there at the version `infra/package.json` pins, run as `npx cdk`. A global `cdk` older than that pin
   refuses the app's assembly ("Cloud assembly schema version mismatch").

   ```sh no-run
   cd infra && uv sync --locked && npm ci --ignore-scripts
   npx cdk bootstrap aws://<account id>/<region>
   ```

4. **Deploy the data stack, then the runtime stack**, in `infra/`. The app builds both stacks on every CDK command,
   so every one of them takes the model's three context values, `cdk destroy` included. The runtime stack builds the
   image from the repository's `Dockerfile` for ARM64 and publishes it; nothing is built or pushed by hand. The values
   are kept in a shell array, which bash and zsh both pass as separate words (an unquoted string is not split in zsh,
   so the app would refuse it):

   ```sh no-run
   ctx=(-c inference_profile=<profile id> -c foundation_model=<model id> -c model_regions=<region,...>)
   npx cdk deploy WorkflowKernelData "${ctx[@]}"
   npx cdk deploy WorkflowKernelRuntime "${ctx[@]}"
   ```

5. **Read the outputs.** Each `cdk deploy` prints its stack's outputs at its end, under `Outputs:`. Read them again at
   any time with `aws cloudformation describe-stacks --stack-name <stack> --query "Stacks[0].Outputs"`.

   | Stack | Output | Used by |
   |---|---|---|
   | `WorkflowKernelData` | `PoolId` | `tools/provision.py --pool-id`; a local run's `WORKFLOW_KERNEL_POOL_ID` |
   | `WorkflowKernelData` | `ClientId` | the client's `--client-id`; a local run's `WORKFLOW_KERNEL_CLIENT_ID` |
   | `WorkflowKernelData` | `DirectoryTable` | `tools/provision.py --directory-table`; a local run's `WORKFLOW_KERNEL_DIRECTORY_TABLE` |
   | `WorkflowKernelData` | `CaseTable`, `Bucket`, `KeyArn` | a local run's `WORKFLOW_KERNEL_CASE_TABLE`, `WORKFLOW_KERNEL_BUCKET` and `WORKFLOW_KERNEL_KEY` |
   | `WorkflowKernelData` | `Repository` | nothing: an image repository the runtime does not use ([Deployment architecture](../architecture/deployment.md)) |
   | `WorkflowKernelRuntime` | `RuntimeArn` | the client's `--runtime-arn` |
   | `WorkflowKernelRuntime` | `ExecutionRoleArn` | the policy check of [Verification](#verification-before-anything-else-is-claimed) |

6. **Provision each person** with `tools/provision.py` ([First sign-in](#first-sign-in)).
7. **Verify** the deployment, in the order [Verification](#verification-before-anything-else-is-claimed) gives,
   before anything else is claimed.

Each person then signs in with the terminal client, as their pool user, from the repository's root:

```sh no-run
uv run workflow-kernel-client --runtime-arn <RuntimeArn> --region <region> --client-id <ClientId> --user <name> --new
```

The image holds the demo's pack and its one set, so a fresh deployment can run [the demo](try-the-demo.md) at
once.

## Verification, before anything else is claimed

In this order, as [the host's design, 4](../architecture/host.md#part-4) sets it. Checks 1 to 3 are commands with an
expected answer, and the deployment is not done until all three are observed; checks 4 to 7 are made with the client,
by watching it. Every check runs again after any change to a policy.

Set the runtime's URL once, in a shell, from the stacks' outputs:

```sh no-run
region=<region>
arn=<RuntimeArn>
url="https://bedrock-agentcore.$region.amazonaws.com/runtimes/$(python3 -c 'import sys, urllib.parse; print(urllib.parse.quote(sys.argv[1], safe=""))' "$arn")/invocations?qualifier=DEFAULT"
session="s-$(openssl rand -hex 32)"
body='{"act": "read", "case": "case-00000000-0000-4000-8000-000000000000"}'
```

1. **An invoke with no token is denied by the runtime.** Expected: `401` or `403`.

   ```sh no-run
   curl -sS -o /dev/null -w '%{http_code}\n' -X POST "$url" -H "Content-Type: application/json" \
     -H "X-Amzn-Bedrock-AgentCore-Runtime-Session-Id: $session" --data "$body"
   ```

2. **A token that does not verify is denied by the runtime.** Expected: `401` or `403`. Send the same request with a
   forged token; if you hold a token of another pool, or of another app client of this pool, send it the same way,
   with the same answer expected.

   ```sh no-run
   curl -sS -o /dev/null -w '%{http_code}\n' -X POST "$url" -H "Content-Type: application/json" \
     -H "X-Amzn-Bedrock-AgentCore-Runtime-Session-Id: $session" -H "Authorization: Bearer not-a-token" --data "$body"
   ```

   The `deploy-check` workflow runs checks 1 and 2 from GitHub, with no member's sign-in
   ([CONTRIBUTING.md](../../CONTRIBUTING.md#in-ci)).
3. **A valid pool user not bound in the case is refused by the host.** Provision a person who is in no case, for
   example `zed` (`tools/provision.py add ... zed zed`, [First sign-in](#first-sign-in)). Sign in as them with the
   case's id, from the resume line of a member's client, and type `/read`. Expected: `refused: the member is not bound
   in the case`. A pool user with no directory item gets `refused: the pool user is not a member` instead.

   ```sh no-run
   uv run workflow-kernel-client --runtime-arn <RuntimeArn> --region <region> --client-id <ClientId> --user zed \
     --case <case id>
   ```

4. **A bound member's act succeeds**: the case's admin types `/read`, and the method's map comes back.

Then the policies: the execution role's (`ExecutionRoleArn`), read with
`aws iam list-role-policies --role-name <role name>` and `aws iam get-role-policy --role-name <role name>
--policy-name <policy>`, and each bucket's and the key's, compared with
[What the app defines](../architecture/deployment.md#what-the-app-defines).

Then the stream, through the deployed runtime, by a bound member with the client:

5. **The stream passes through.** Type a message, a plain line, that opens the agent's turn: the agent's text appears as it is
   written, before the turn's usage line. If the whole reply appears at once at its end, the platform held the
   stream.
6. **A long silent step keeps the stream open.** When the agent's model takes a minute or more before its first text,
   the client waits and the turn ends with its reply. A stream cut instead ends with the client saying so.
7. **A closed connection stops the act.** Press Ctrl-C while the agent's text streams, then sign in again with the
   resume line. The next act is served, and `/events` shows the stopped turn with no reply.

## Users

People are added by the operator, never by themselves: self sign-up is off. A person signs in with the terminal
client, as their pool user, and works cases with one line per act: a plain line is a message, an action starts
with a slash, and `/help` lists them.

### First sign-in

`tools/provision.py add` creates a person's pool user, maps their `sub` to the member id they act as, and adds them to
`case-openers` only with `--opener`. Its two positional arguments are the pool user's name (what the person types at
`--user`) and the member id (what cases name them by). It sends no invitation. It generates an initial password and
prints it once (`--prompt` asks the operator to type one instead), stores it nowhere, and the operator hands it to the
person by a channel of their own. The password is temporary: at the first sign-in the client asks for a new one,
twice, and the pool requires it before it issues any token.

```sh no-run
uv run python tools/provision.py add --opener --profile <operator profile> --region <region> \
  --pool-id <PoolId> --directory-table <DirectoryTable> <pool user name> <member id>
```

MFA is optional in the sample, with TOTP its only factor. The client answers a TOTP challenge for a user who has
enrolled, but it does not enrol anyone. A user enrols through the Cognito API (`AssociateSoftwareToken`, then
`VerifySoftwareToken`, then `SetUserMFAPreference`), for example with the AWS CLI and an access token of their own. A
real deployment requires MFA and gives its users an enrolment path ([Hardening](#hardening-for-a-real-deployment)).

## Settings

The host reads its configuration from the environment once, at start: a missing or invalid value stops it before it
serves. The runtime stack sets the first eight, and the image sets the next four; a local run sets them all itself.
The host, deployed or local, also does not start with LangChain's `LANGCHAIN_TRACING` or `LANGCHAIN_HANDLER` set, or
with `LANGSMITH_TRACING`, `LANGSMITH_TRACING_V2` or `LANGCHAIN_TRACING_V2` set to true, nor with a
`WORKFLOW_KERNEL_MODEL` that is an application inference profile ARN ([the host's design, 6](../architecture/host.md#part-6)).

| Variable | Required | Meaning | Set by |
|---|---|---|---|
| `WORKFLOW_KERNEL_REGION` | yes | the region of the pool, the tables, the bucket and the model | the runtime stack |
| `WORKFLOW_KERNEL_POOL_ID` | yes | the Cognito user pool's id (`PoolId`) | the runtime stack |
| `WORKFLOW_KERNEL_CLIENT_ID` | yes | the pool's one app client's id (`ClientId`) | the runtime stack |
| `WORKFLOW_KERNEL_CASE_TABLE` | yes | the case table (`CaseTable`) | the runtime stack |
| `WORKFLOW_KERNEL_DIRECTORY_TABLE` | yes | the directory table, read only (`DirectoryTable`) | the runtime stack |
| `WORKFLOW_KERNEL_BUCKET` | yes | the bucket for journal lines too large for an item (`Bucket`) | the runtime stack |
| `WORKFLOW_KERNEL_KEY` | yes | the store's KMS key, its ARN or id (`KeyArn`) | the runtime stack |
| `WORKFLOW_KERNEL_MODEL` | yes | the agent's model or inference profile id | the runtime stack |
| `WORKFLOW_KERNEL_PACK` | yes | the pack's root: its index pins its methods and its systems' fixtures | the image: `/app/pack` |
| `WORKFLOW_KERNEL_SET` | yes | the set whose data the pack's systems serve | the image: `/app/pack/sets/new-beans` |
| `WORKFLOW_KERNEL_METHODS` | yes | the folder of the methods a case may join: the pack's own methods | the image: `/app/pack/methods` |
| `WORKFLOW_KERNEL_HOST` | no | the listener's address; `127.0.0.1` when unset | the image: `0.0.0.0`, inside the container |
| `WORKFLOW_KERNEL_PORT` | no | the listener's port; `8080` when unset | nobody: the default |
| `WORKFLOW_KERNEL_ACT_SECONDS` | no | each act's wall-clock cap; 720 when unset, refused at 780 or more | nobody: the default |

## Operator permissions

Three kinds of credentials touch a deployment; none of them is the runtime's role.

- **The deployer.** `cdk bootstrap` creates the CDK's bootstrap stack, with its roles, bucket and container
  repository, once per account and region, and needs the rights to create them. `cdk deploy` then works through the
  bootstrap's roles: the deployer needs `sts:AssumeRole` on `cdk-hnb659fds-deploy-role-*`, `-file-publishing-role-*`,
  `-image-publishing-role-*` and `-lookup-role-*` in the account, and those roles do the rest.
- **The provisioner** (`tools/provision.py`): `cognito-idp:AdminCreateUser` and `cognito-idp:AdminAddUserToGroup` on
  the pool, and `dynamodb:PutItem` on the directory table. Nothing else writes the directory.
- **A local run's operator** (`tools/local_host.py`): the preflight's `bedrock:GetInferenceProfile`,
  `bedrock:GetFoundationModel` and `bedrock:InvokeModelWithResponseStream`, and the execution role's own actions
  ([What the app defines](../architecture/deployment.md#what-the-app-defines)): the model, whole or streamed; the case table read and
  conditionally written; the directory table read; the bucket's case prefix read and written; the store's key through
  DynamoDB and S3.

## Local runs

`tools/local_host.py` runs the deployed host's app on the operator's machine, from the same settings, on `127.0.0.1`
only. In front of it runs a model of what AgentCore Runtime does before a request reaches the container
(`tools/session_pins.py`): it pins a session to the first user who uses it, and it answers a container's error with
the platform's own HTTP 424. The launcher serves only after the Bedrock preflight reports `ok`
([CONTRIBUTING.md](../../CONTRIBUTING.md)).

A local run needs a deployment. It uses the operator's own AWS credentials (the standard chain), not the runtime's
role; it reads and writes the deployed stores (the case and directory tables, the bucket, the key) and calls the
pinned model. It is serialised with every other writer of a case, deployed or local, by the case's lock. Its users
sign in to the pool as for the deployed host.

The whole route, from the repository's root, with every variable of [Settings](#settings) taken from the stacks'
outputs, and the pack, the set and the methods pointing at the repository's demo pack:

```sh no-run
uv sync --locked --extra bedrock --extra host --extra client
export AWS_PROFILE=<operator profile>
export WORKFLOW_KERNEL_REGION=<region> WORKFLOW_KERNEL_MODEL=<profile id>
export WORKFLOW_KERNEL_POOL_ID=<PoolId> WORKFLOW_KERNEL_CLIENT_ID=<ClientId>
export WORKFLOW_KERNEL_CASE_TABLE=<CaseTable> WORKFLOW_KERNEL_DIRECTORY_TABLE=<DirectoryTable>
export WORKFLOW_KERNEL_BUCKET=<Bucket> WORKFLOW_KERNEL_KEY=<KeyArn>
export WORKFLOW_KERNEL_PACK=demo WORKFLOW_KERNEL_SET=demo/sets/new-beans WORKFLOW_KERNEL_METHODS=demo/methods
uv run python tools/local_host.py
```

The launcher runs the Bedrock preflight, then serves the host on `127.0.0.1:8080`. Then each person, in a terminal of
their own, as their pool user:

```sh no-run
uv run workflow-kernel-client --local 8080 --region <region> --client-id <ClientId> --user <name> --new
```

The listener is on `127.0.0.1` only: `lsof -nP -iTCP:8080 -sTCP:LISTEN` shows it.

## Cost

Every cost below is the account's, at the services' own prices. The pricing pages are the source:
[Amazon Bedrock](https://aws.amazon.com/bedrock/pricing/),
[AgentCore](https://aws.amazon.com/bedrock/agentcore/pricing/),
[DynamoDB](https://aws.amazon.com/dynamodb/pricing/), [S3](https://aws.amazon.com/s3/pricing/),
[KMS](https://aws.amazon.com/kms/pricing/), [Cognito](https://aws.amazon.com/cognito/pricing/),
[ECR](https://aws.amazon.com/ecr/pricing/) and [CloudWatch](https://aws.amazon.com/cloudwatch/pricing/).

- **Idle**, with no act running: no model call is made. AgentCore Runtime bills a session's CPU and memory while the
  session lives (it ends 15 minutes after its last request) and nothing when none does. What remains is the KMS key's
  monthly fee, the tables' storage and continuous backups (on demand, so no request is billed), the buckets' and the
  images' storage, the logs' storage, and Cognito's monthly active users.
- **Per act**: the model's tokens, by far the largest part, and the runtime session's CPU and memory for the act's
  seconds; the table writes and the bucket's requests are small beside them. The client's usage line after each turn
  shows the turn's time and its tokens: in (with the share read from the cache) and out. Multiply them by the model's
  prices; the [engineering notes](../development/engineering-notes.md) record the prices of the models the project ran,
  with their source. An act is bounded by its caps: at most 20 model steps in the agent's turn, each with at most 16,384 output
  tokens, and the act's 12-minute wall-clock cap.
- **Per demo case**: the sum of its acts. [Try the demo](try-the-demo.md) walks one; its turns' usage lines give its cost.
- **Retained after removal**: the key's monthly fee until its deletion, and the stores' storage until they are deleted
  ([Cleaning up](#cleaning-up)).

Set an AWS Budgets alert on the account before the first act.

## Hardening for a real deployment

The sample's defaults are not a real deployment's. For one, we recommend:

- **MFA required**, not optional (TOTP), for every user of the pool.
- **The Cognito Plus feature plan with threat protection** enforced, which detects and acts on malicious sign-in
  attempts and compromised credentials. It is a paid plan, so the sample leaves it off.
- **The VPC network mode** for the runtime, with a VPC endpoint for each service the host calls
  ([Network](../architecture/deployment.md#network)).
- **SRP or a passwordless flow** for sign-in, where a client dependency that implements it is acceptable, so that no
  password ever leaves the person's machine.
- **A retention period** on the runtime's log groups, and the data protection policy of
  [Switching tracing on](#switching-tracing-on).
- **Tracing, with redaction**: switch on the runtime's tracing only with members' text redacted at capture time, and
  a CloudWatch Logs data protection policy on its log groups ([Switching tracing on](#switching-tracing-on)).
- **The deployment's checks on every change**: the denials, the host's refusals and a bound member's act, and the
  policies against the design, again after any change to a policy ([Security](../architecture/security.md)).
- **Cost bounds of its own**: the sample bounds an act only by its caps (20 model steps, 16,384 output tokens a step,
  12 minutes); [Cost](#cost) lists the rest.

## Cleaning up

Removing the stacks leaves every store behind: their removal policy is to retain them, so a `cdk destroy` deletes no
table, bucket, pool or key, and the cases stay. To remove a deployment entirely:

1. Remove the stacks, the runtime's first, in `infra/`, with the same context as the deploy:
   `npx cdk destroy WorkflowKernelRuntime "${ctx[@]}"`, then `npx cdk destroy WorkflowKernelData "${ctx[@]}"`, with
   `ctx` set as in [First deploy](#first-deploy).
2. Lift the deletion protection the stores carry:
   - the case and directory tables: `aws dynamodb update-table --table-name <table> --no-deletion-protection-enabled`;
   - the user pool: in the Amazon Cognito console, turn the pool's deletion protection off. The CLI's
     `update-user-pool` resets every setting it is not given, so the console is the safer path.
3. Delete what was retained:
   - the user pool, and with it every user;
   - the case table and the directory table;
   - the journal bucket and its access-log bucket, each emptied first;
   - the store's KMS key: schedule its deletion (7 to 30 days; it is billed until then, and once it is deleted every
     journal line it encrypted is unreadable);
   - the data stack's image repository, which the runtime does not use;
   - the runtime's log groups in CloudWatch Logs.
4. The CDK bootstrap (its `CDKToolkit` stack, with its bucket and its container repository, which holds this
   deployment's images) is shared by every CDK app in the account and region. Remove this deployment's images from
   it, and remove the bootstrap itself only if nothing else uses it.

While retained, the stores cost what [Cost](#cost) lists for an idle deployment: the key's monthly fee and the
tables', backups', buckets', images' and logs' storage.

## Switching tracing on

Tracing is off in the sample. LangChain's own tracing (LangSmith) is switched off in code for every turn, and the host
does not start when its variables are set ([Settings](#settings)); what follows is the runtime's tracing. To switch it
on, as the AWS documentation's
[Send AI agent telemetry](https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/omni-send-ai-agent-telemetry.html)
and [Protect sensitive data](https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/omni-data-protection.html)
describe for CloudWatch:

1. Set `tracing_enabled=True` on the `Runtime` in `infra/stacks.py`. The construct then adds the log delivery and the
   X-Ray resource policy; the role's X-Ray, metrics and log grants are there already.
2. Start the host under the AWS Distro for OpenTelemetry: add `aws-opentelemetry-distro` to the `host` extra and
   start the image's command under `opentelemetry-instrument`. The runtime injects `AGENT_OBSERVABILITY_ENABLED=true`,
   which sets the export defaults; do not set them again.
3. Redact at capture time what must never leave the host: set `AWS_REDACT_SPAN_ATTRIBUTES` in the runtime's
   environment to the attributes that carry members' text, for example
   `gen_ai.input.messages,gen_ai.output.messages`, so their values are exported as `REDACTED`. Do not set
   `AWS_GENAI_CONTENT_EXTRACTION_OPT_OUT=true`, which keeps prompt and response text in the spans. A CloudWatch Logs
   data protection policy on the runtime's log groups masks sensitive patterns in its logs at ingestion as well.
4. Synthesize and test as for any change: cdk-nag stays at 0, and the template tests are updated for the new
   resources.
