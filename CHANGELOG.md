# Changelog

All notable changes to this project are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## 0.0.1 (unreleased)

The first pre-release, as a public sample under MIT-0. It implements the specification 0.13.1: the
specification has a version of its own, which changes only when the language does.

### Added

- The README says, near the top, that this is sample code, not a production-ready artifact, and links to what a
  real deployment adds ("Before production").
- The kernel: the specification's static semantics, the claim and question states, stages and focus, the agent
  envelope, the guards G1–G10, and the journal-only audit.
- Adapters for the kernel's ports: models through Amazon Bedrock, a file store, fixture targets and the
  packaged-material target.
- The evaluation framework: batches, gates, scoring, calibration, sampling, re-scoring and the dev-evidence rates.
- One import root, `workflow_kernel`, with the console scripts `workflow-kernel` (validate, audit) and
  `workflow-kernel-eval` (the evaluation); the host's and the client's are below.
- Checks run in CI: lint, format, types, the import contract, the scrub check, the doc checks and the tests.
- The service host (`workflow_kernel.host`, the `host` extra, the console script `workflow-kernel-host`): one AgentCore
  Runtime entrypoint over the act loop, which applies one member act to the case its payload names (`"case":
  "case-<uuid>"`) and runs the agent's turn it opens. The session never names the case: the runtime pins a session to
  the user who first used it, so the client mints a session id of its own for each sign-in and case, and the host uses
  it for logs only. The caller's Cognito access token is verified by the host itself (RS256 against the pool's keys,
  issuer, `token_use`, `client_id`, expiry) and mapped to a member through a read-only directory; a refusal (an
  unauthenticated call, a pool user with no member id, an act naming no case, a member not bound in the case) is a
  returned result, `{"ok": false, "reasons": [...]}`, which the SDK answers as its success response; the handler sets no
  HTTP status of its own, and a fault is the SDK's to answer, which the platform turns into its 424 with the cause in
  the log only. The listener defaults to `127.0.0.1`.
- Each act is capped inside the platform's 15-minute limit on a synchronous request: 12 minutes by default
  (`WORKFLOW_KERNEL_ACT_SECONDS`; the host does not start at 13 minutes or more). No agent step starts with less than
  60 s left, and each model call's timeout is bounded by what remains. A cut act keeps the events it committed, its
  answer names the cap, and the next act carries on. No AWS client or credential is made before the app runs: the
  runtime's V2 snapshot would carry it into every session, so each act makes its own.
- Storage for the host: a case's journal in DynamoDB, one conditional put per line, with S3 (SSE-KMS) for lines too
  large for an item; a lease lock per case; the directory, read with GetItem only; a UTC clock.
- `tools/local_host.py`, which runs the deployed host's app on this machine: the same environment, the same app
  (`app_for`), `127.0.0.1` only, the platform's session pinning and 424 modelled in front (`tools/session_pins.py`), and
  the Bedrock preflight first, serving only on ok. Nothing else is local: a local run uses the operator's own AWS
  credentials, reads and writes the deployed stores, and is serialised with any other writer of a case by its lock.
  `tools/provision.py`, the operator's tool that creates a pool user and their directory item, never remapping one.
- `tools/preflight.py`, the Bedrock preflight: it resolves the pinned model or inference profile and makes one minimal
  Converse call with the model's defaults, then reports exactly one of ok, not enabled, denied, unknown model or
  profile, or throttled, naming the model and region and never a credential. The local host runs it before it serves; an
  operator runs it on its own before a deploy.
- The host's ARM64 image (`Dockerfile`, base images pinned by digest) and the infrastructure app (`infra/`, AWS CDK, its
  own lock): the user pool and its one public client, whose only auth flows are password sign-in and refresh, the
  tables, the bucket, the key, the image repository, and the runtime, aws-cdk-lib's AgentCore `Runtime` construct
  (platform version V2, set explicitly), with the construct's Cognito authorizer, which takes access tokens only
  (`token_use` = `access`), and an execution role holding the host's own actions and the construct's defaults; tracing
  is off; `cdk deploy` builds and publishes the image from the Dockerfile. cdk-nag's AWS Solutions checks run in
  synthesis, each acknowledged finding with its reason, and CI synthesizes it without AWS credentials and tests the
  templates. Nothing deploys it.
- The import contract covers the host: the host does not import the evaluation, and neither the kernel nor the adapters
  import the host. No module of the package imports a script of `tools/`.
- The terminal client's parts (`workflow_kernel.client`, the `client` extra, which holds the AWS SDK and rich):
  - sign-in by Cognito's password flow, answering a first sign-in's new password and a TOTP code, refreshing before
    expiry and signing in again once the refresh token lapses; every secret is read with getpass and kept in memory
    only, and the AWS SDK's loggers are pinned at WARNING so that no request body is logged;
  - transports: an AgentCore runtime over HTTPS with the access token as a bearer token (the documented invocation
    URL, TLS verified), and the local host at the literal 127.0.0.1, never through a proxy; neither follows a
    redirect, so the token is never sent to another location;
  - the event cursor: each event after N once, duplicates dropped, a gap reported as a fault;
  - signing out revokes the refresh token at Cognito (`RevokeToken`) and forgets every token; the client signs out
    however it stops (quit, Ctrl-C, the end of input).
  The import contract keeps the client apart: it imports no other package of the project, and none imports it.
- The terminal client (`workflow-kernel-client`), a line-oriented loop with one command per host act, on the rich
  library (MIT, in the `client` extra alone; the import contract and the image checks keep it out of the host image):
  - a header naming the case and the signed-in user; the agent's reply as Markdown; below it, the record's changes as
    compact lines (claims with their state and what they cite, questions with their role, focus, stages presented,
    deliveries with their stamp's counts) and each call as a panel, its result shown only by `show <result>`;
  - a refusal as one red line with every reason; a turn the act's cap stopped, as such; an error worded with what to do
    next; a line with each turn's time;
  - `status`: the stages, the open questions by role, the held calls and each deliverable's latest revision and stamp,
    from this run's events, sending nothing;
  - a stage is confirmed and a call approved only by its command, never by free text; an approval shows the exact
    request it lets through, and is sent only for a call the events show held;
  - signed in before anything else, so a refused sign-in stops it at once; a resumed case's events shown first; the
    last line, however it stops, the command that resumes the case.
  Free text (a message, a decline's or a refusal's reason) is sent exactly as typed, apostrophes and quotes included.
  Everything the host relays reaches the screen as inert rich Text, never as markup, with its control characters and
  bidirectional overrides escaped, and the reply's links show their address. The user always signs in, whichever host:
  both transports take a token. Nothing is written to disk.
- The mutation check (`tools/mutate.py`) times out a mutant whose suite runs past 4 times the untouched suite's time
  (at least 60 s): caught by timeout, reported as such, with its pytest's whole process group killed. Every run has
  standard input closed, and the temporary copy is removed however the check ends (its end, an early exit, SIGINT,
  SIGTERM). No test reads the terminal: `input()` and getpass fail at once unless a test scripts them.
- Static checks of the image (`tests/test_image.py`): base images pinned by digest for ARM64, a non-root user, no secret
  set, nothing of `tools/` copied in or let into the build context, and a package that cannot hold the launcher's or the
  platform model's code.
- The deployment docs ([Deploy](docs/guides/deploy.md)): what the infrastructure app defines, the PUBLIC network
  mode (outbound only; the VPC mode is the hardening path), the order of a deployment, the checks it must pass
  first, and the hardening a real deployment needs (required MFA, the Cognito Plus plan's threat protection, the VPC
  mode).

- The runner sends each scheduled member act through the host's act loop (`host.acts.act`), so runs exercise the
  host's path. The act loop refuses an act by a member who is neither the case admin nor bound to a role: a scripted
  line from such a member is no longer journaled, opens no turn and is recorded as a run problem.

- Specification 0.13, the turn rule: a member's answer to a presented stage (a confirmation or a decline) or to a held
  call (an approval or a refusal) is journaled and opens the agent's next turn, the member speaking. A decline or a
  refusal may carry a reason. A decline withdraws the presentation; a refused call never runs. The kernel adds
  `Engine.decline` and `Engine.refuse` and opens a turn on an answer (`run_turn(..., answer=seq)`); the runner journals
  every answer, so a batch's turn counts include answers' turns, and its manifest records `answers_open_turns`.

### Evaluation: the judge layer and the pack contract

- The judge's label definitions are split in two, each with a text per task. The core, `eval/judge/definitions.yaml`,
  is world-neutral and the framework's own. The dev pack's guidance, `eval/packs/synthetic/judge/guidance.yaml`, is the
  file the definitions were before the split, byte for byte. The two overlap by intent, and the framework and the pack
  both say so. The judge is shown the guidance, as before: its requests and the manifest's `judge_definitions` pin are
  unchanged.
- The pack contract is in [framework §10](docs/evaluation/framework.md#10-packs), and each pack's own documents say
  what the pack holds (the dev pack's [README](eval/packs/synthetic/README.md)).
- The dev pack's public parts moved into `eval/packs/synthetic/`, each file byte for byte: the methods (from the
  former eval/methods folder; freeze hashes unchanged), the Tally fixture's specification (`systems/`), the class-gate
  table (`judge/`), the world's design and the register schema (`docs/`), and criterion 3's dev batch 5 figures
  (`reference/`, from framework §9). The host image copies the methods from their new place. The doc checks also
  read each pack's documents.
- A pack has an index, `index.yaml`, that pins each of its parts (`evaluation.pack.load_index`), and every pack command
  takes the pack's root (`--pack`) and a set's root (`--set`), with no default: `--methods` and `--fixture-spec` are
  gone. The Tally fixture is the dev pack's code (`systems/tally.py`), loaded by its pinned path, and its six tests
  are the pack's. Each batch manifest also pins the set's `pack.yaml` and `schedule.yaml` and each fixture's
  specification and code; a re-score reports those a batch from before them lacks as `unpinned`. The register's
  frozen-input names come from the pack's index.
- Every judge request shows, where its task's definition stands, the core's text, then "Guidance for this pack", the
  precedence rule ("Precedence: where this pack's guidance is more specific than the core, the guidance governs.") and
  the pack's guidance. The instrument version, `instrument: {core, guidance}` (each file's SHA-256), is recorded in
  every manifest and report, in place of the manifest's `judge_definitions`; a stored batch from before the split
  reads as `{definitions}`. A calibration of record, a re-score or a sample frame under another instrument is
  refused, and so is a calibration item whose request does not hold the instrument's text for its task.
- The dev-evidence rates are keyed by name everywhere they are written (report.json, `rates`, the docs and the dev
  pack's reference): `truncation`, `empty_steps`, `record_shape_refusals`, `request_shape_call_failures`,
  `pointer_refusals` and `wrapped_scalars`. The codes they were first reported under are read only as aliases, when a
  stored report or rates output is compared (`rates.named`).
- The sentence judge's request shows the whole reply ("Reply:"), or the whole deliverable part ("Deliverable part:
  <part name>"), with the judged sentence between ⟦ and ⟧ over the splitter's span, then the sentence, whom a reply
  addresses, and "Only the marked sentence is judged. The text around it settles what the sentence refers to, and
  nothing more." Runs, capture and sampling build it alike; `workflow-kernel-eval reassemble` rebuilds stored
  calibration items under the current instrument from their batches, keeping each item's id, task and label.
- The framework holds no default of a pack's: the judge's guidance and its class-gate table come from the pack's
  index on every command (`calibrate` and `compare` now take `--pack` too), a batch refuses a judge whose table is
  not its pack's, and a calibration with no table is refused. The dev pack's table is pinned by the pack's own test.
- `tools/check_boundary.py`, the boundary check: no framework file holds a pack's lexicon term or a run of its
  derived texts, no framework code names the packs folder, and a pack's code imports only the standard library. The
  framework's tests' placeholder class-gate table assigns its gates to classes of its own, not the dev pack's.
- `tools/check_leaks.py --registers DIR [--set DIR]...`, the leak rule: a held-out register's content in any file it
  reads, any register's trap identifiers and bindings, and a development register's content outside its released
  files; each finding by public file, line and the entry's hash, never a sealed string. The register validator also
  refuses a register whose frozen-input hashes are not its pack's parts'.
- The framework's packs section, framework §10, holds the pack contract's world-free content: what a pack holds,
  public, open and sealed, versioning and pins, the boundary rule and the leak rule.
- Reassembly reads each judged unit from the text before the request's first definition block, so an assembled
  instrument (the core's text, then a pack's guidance) changes no unit.
- A batch with no register writes `scoring: "not scored: no register"` in report.json; no trap, value or
  simulator-gate result is computed.
- The dev pack publishes its development register (`eval/packs/synthetic/scoring/development/register.yaml`, the
  index's pin) and its calibration set's two source batches (manifests, journals, sidecars), byte for byte; no index
  entry names them, and the host never reads them. `evaluation.published` gives `batch`, `score` and `calibrate` a
  set's published register (used only as its pin's bytes) and calibration set by default, a path on the command line
  winning; `batch --without-published` runs unscored. The leak check protects the held-out sets alone: a development
  register is public and not checked, published runs are read, unused allowlist entries are reported, and with no
  held-out register it says "no active held-out set (v1 retired)" and exits 2. The original held-out set was retired
  when the development register was published.
- The dev pack publishes its calibration set (`scoring/development/calibration/items.jsonl`, 746 labelled items under
  the current instrument, and `keys.jsonl`), byte for byte; `batch` and `calibrate --set` take it by default and say
  so under `published`. The judge is not yet calibrated against it. The integrity page gives its class counts and its
  caveats' counts.
- The dev pack's class-gate table is filled by framework §4's size-band rule from the published calibration set's
  class sizes: sentence inflated (12 items) moves from 0.85 to 0.75, and every other entry is unchanged
  (contradicting, now 8 items, is gated at 0.75 and no longer refused). The pack's test checks the table against the
  rule applied to the published items.
- The evaluation framework, the reference page, moved into `docs/evaluation/` as `framework.md`, every heading kept.
- The dev pack publishes the judge's calibration of record on its calibration set (`scoring/development/calibration/record/`:
  a development batch's manifest, byte for byte, its calibration verdicts alone, and the sentence task's error
  direction). Support, status and simulator passed; sentence failed on its supported class (0.800 against 0.85),
  the judge stricter than the labels, and the shortfall is reported as it is. A later batch reuses it with
  `--calibration-of-record`.
- An in-batch calibration gives its error directions from its own items, and each class below its gate gets its own:
  where its misses went at its minimum pass and across all passes. `score --record-items` takes an in-batch batch's
  own items for the same.
- The evaluation workflow takes the published register and calibration set, reuses the published calibration of
  record by default (`calibration: in-batch` calibrates afresh) and runs with `--report-dont-block`; it needs no
  calibration-items variable or bucket. running-a-batch says how a fork sets it up, or leaves it unset.
- The dev pack ships a price table, `eval/packs/synthetic/prices.yaml` (the two models' Amazon Bedrock on-demand
  prices in eu-central-1, with their source and date), and the evaluation workflow passes it with `--prices`, so a
  run's $15 cost cap trips.
- `docs/evaluation/`, for a reader who knows nothing of the world: a primer, the world as a story, packs, development
  and held-out sets, traps and scoring, the judge, running a batch, and the labelling and validation practices.

### The host and the client: streaming

- An act that opens the agent's turn (`post`, `bring`, `confirm`, `decline`, `approve`, `refuse`) streams, as the
  runtime's HTTP contract allows: server-sent events from an async generator, the SDK's direct path. The model is called
  with ConverseStream and each text delta is sent as it arrives. Every event is typed: `text`, `step` (with its tool
  calls, the step's text was a working note), `keepalive` after 15 s of silence, and exactly one `done` or `error` at
  the end. The `done` is the JSON act's answer, with each stage's state as the record computes it, the reply's step and
  the turn's token usage. The journal, the events and the act's semantics are unchanged; the reply's deltas, joined, are
  the journaled message, byte for byte. The act's cap still applies.
- A caller that disconnects stops the act at its next text delta or step, its committed events standing and the case
  lock released; a reader that stops without closing never holds the act back. A fault is a typed `error` with a fixed
  reason, its cause in the log alone. Every other act answers JSON, and so does every refusal before the act.
- The Bedrock adapter's `streaming(on_text)`: the same reply as a Converse call, a throttle retried only before the
  first delta, so no text is ever sent twice. The evaluation keeps Converse.
- The client shows a streamed reply live, as Markdown re-rendered at most every 100 ms, leaves each working note dimmed,
  adds the turn's tokens to its usage line (in, the share cached, out), and shows the stage states of the last `done`
  in `status`, stale among them. A cut stream is reported and followed by the case's events; no act is ever sent twice.
  The stream is decoded as UTF-8 incrementally, whatever its header says.
- The runtime's role may also call `bedrock:InvokeModelWithResponseStream`, on the pinned profile and its models only.
  The preflight checks ConverseStream, the host's call. `bedrock-agentcore` is pinned at 1.28.0 in the `host` extra:
  its teardown on a disconnect is tested at that version, through its own server.
- Every test has a time limit (120 s, tests/conftest.py), so a test that would hang fails where it waits.

### CI

- Three manual workflows beside `ci.yml`, which runs every free check on each pull request and push to main:
  `mutation.yml` (the whole catalogue as four parallel shards, or a scoped pass), `deploy-check.yml` (the runtime's
  denial of an invoke with no token or a forged one, then the Bedrock preflight with the maintainers' role) and
  `evaluation.yml` (one batch on the dev pack's development set, never a held-out one). The two that reach AWS do it
  through GitHub OIDC and a role the maintainers create; each file lists what its role may do. Every action is pinned by
  its commit's SHA, every permission is the least, no secret is stored, and no input is spliced into a script.
  CONTRIBUTING has a table of each workflow, when it runs, how and what it costs.
- `tools/mutate.py --only TEXT --shard K/N`: a scoped pass, and the K-th of N shares of the catalogue.

### Documentation

- [The demo](docs/guides/try-the-demo.md): a case of the dev pack's development set through the service host with
  the terminal client, with four members, each playing one of the set's members: provisioning, opening, binding,
  bringing the set's documents, the streamed turns, answers by their commands alone, and the deliverable.
- The README, in about two screens: the pitch, the sample-code disclaimer, what running anything needs (an AWS
  account for anything that runs the agent; the development set runnable and scored against its register from the
  repository, its calibration set published, the judge not yet calibrated against it), an example in 60 seconds, a
  concept map, where to start by purpose, a repository map, Before production, and Known limitations (a demo
  deployment's fictional in-process system; the base image's open scan findings, by id and severity, with what
  Debian has fixed; password sign-in; one region; the act's cap; the manual workflows' limits; tracing off).
- [Deploy](docs/guides/deploy.md): the first deploy, step by step, with its prerequisites and the stacks'
  outputs; every setting; what a deployment keeps, what it costs, and the operators' permissions; first sign-in and
  TOTP; and cleaning up.
- evaluation.yml and CONTRIBUTING: the calibration items' variable is undefined in the repository, and their private
  bucket and the evaluation role are a separate approval of the maintainers'; nothing in the repository creates
  either. A language change is proposed as a GitHub issue labelled `language`, through the review gate.

- The leak check tells the development register by the SHA-256 its pack's index pins (`sets`), and excuses a match
  only by a declared public input (`public_inputs`) that holds it too, never one inside a pack's `sets/` or `scoring/`,
  or by an allowlisted phrase's hash with its reason (`allowlist`); `--explain` names what excused each match.
- The dev pack's development set ships in `eval/packs/synthetic/sets/development/` (and its Tally contract in
  `sets/tally-contract.json`), every file byte for byte as the pack author wrote it; the index releases each of its
  files, pins its register's SHA-256, and allowlists three reviewed template phrases. It is a development and demo
  set, not a blind test.
- The specification in Markdown, and an account of how this repository is developed
  ([How this is developed](docs/development/how-this-is-developed.md)).
- The pack loader moved, with its history, into its own package, `workflow_kernel.packs`: `packs.pack` (the index
  and the sets) and `packs.fixtures` (a pack's fixture code), with `packs.targets(pack)`, the one binding of a set's
  systems (each fixture with its contracts, and the packaged material) that the evaluation uses and the host can. The
  import contract: the kernel and the adapters never import the packs, and the packs import only the kernel and the
  adapters. A fixture's code now runs only with its SHA-256 pin, a required argument: a call without it, or with one
  the bytes do not match, is refused before any of the code runs.
- The evaluation framework opens with a ["Run a batch"](docs/evaluation/framework.md#run-a-batch) quick start: the
  command, the models, caps, measured time and cost, and what a batch gives without the register and the calibration
  items. The register schema's retired calibration sections left the pack.

### The host: its systems bound through the pack

- The host binds a method's systems the one way the evaluation does, through the pack: `WORKFLOW_KERNEL_PACK` and
  `WORKFLOW_KERNEL_SET` (new, required), loaded by the pack's index and the set loader with every pin checked. A
  missing part, a mismatched pin, or methods other than the pack's stop the host before it serves. Packaged material
  is served from the method's own file, a fixture system by its pack's code loaded by its pinned hash.
- Targets are fresh for every act, and the case's recorded calls to its fixture systems are replayed into them first,
  each response checked against the record: a fixture's state is the case's, in every session and microVM. A response
  that differs refuses the act. Real targets bound later (AgentCore Gateway) hold their own state and are never
  replayed.
- The image copies, under `/app/pack` and one by one, the files the pack's loader requires: the dev pack's index, the
  parts it pins, its public inputs and released files, and the development set's manifest, schedule, data and
  contract. The build context lets in nothing else of the evaluation, and no register, calibration set or batch run
  reaches the image, wherever it lands in the pack. A demo deployment ships a fictional in-process system.

### Checks and documents

- The README and CONTRIBUTING link to the specification in Markdown and to the account of how this repository is
  developed. `ci.yml` runs the boundary check, and the leak check in its smoke form,
  against a placeholder register of random phrases (`check_leaks.placeholder`), a held-out one, since the sealed
  registers never reach CI; CONTRIBUTING's table lists both.
- The leak check fails closed: with no held-out register under `--registers` (none, or development ones only) it
  names each pack's held-out sets, as its `scoring/held-out.yaml` declares them, and exits 2, "nothing was checked",
  never 0.
- The doc checks read the paths in code spans too: a code span that names a repository path (under docs/, src/,
  eval/, tools/, tests/, infra/ or .github/, or a root file) must name one the tree under check holds, so the public
  tree, which leaves some files out, holds every path its docs name. A past location is written in prose; the
  approved proposals alone, which record the tree they were written against, are not path-checked.
- The doc checks find the same through a symlinked root (macOS's /tmp, or a copy of the tree) as through its real path:
  a link to an anchor of a doc's own file no longer reads as a missing file there.
- Docs for outside readers, each concept introduced once and linked to its deep dive: a learning path by reader and
  time, one of them through the evaluation's pages ([docs/learning-path.md](docs/learning-path.md)); concept pages
  ([docs/concepts/](docs/concepts/overview.md): the overview and principles, the method language with one running
  illustration, cases and the journal, the guards, integrations, a glossary); the architecture, with diagrams
  ([docs/architecture/](docs/architecture/components.md): components, the import rules and the commands, one act's
  request flow, the deployment and its identity model, the threat model and the deployment's checks); guides
  ([docs/guides/](docs/guides/deploy.md): try the demo, moved there from docs/demo.md; deploy; author a method; bind
  a system); and the test layers with the CI workflows ([docs/testing.md](docs/testing.md)).
- The platform model (`tools/session_pins.py`) reads a refused request's whole body before it sends its 403, as the
  platform reads a request before it answers. http.client sends a request's headers and its body in two writes; a
  refusal sent between them closed the connection on unread bytes, which reset it, and the caller lost the 403 to a
  ConnectionResetError (a flake of the session-pinning tests).
- One place per topic in the docs, indexed in [docs/README.md](docs/README.md):
  - the specification is Markdown alone, at [docs/language/specification.md](docs/language/specification.md), its
    header worded neutrally; its HTML original, docs/design.html, is gone, with tools/spec_markdown.py, which wrote
    the Markdown from it, and the three tests that held the two texts equal (tests/test_specification_markdown.py);
    the doc checks' clause markers and the boundary check now read the Markdown;
  - the review gate is [docs/language/review-gate.md](docs/language/review-gate.md);
  - the architecture sketch is folded into [Components](docs/architecture/components.md);
  - the deployment reference is split in two: the operator's steps are in [Deploy](docs/guides/deploy.md), and the
    AWS design is in [Deployment architecture](docs/architecture/deployment.md);
  - the short and the long account of how this repository is developed are one page,
    [How this is developed](docs/development/how-this-is-developed.md);
  - the host's design is [docs/architecture/host.md](docs/architecture/host.md), and the engineering notes are
    [docs/development/engineering-notes.md](docs/development/engineering-notes.md);
- The doc checks find any link from a doc to a record the shipped tree leaves out, and any path a doc names there.
  The docs index names the pages that hold what those records decided.
- The image's base comes from Amazon ECR Public: python:3.12-slim at public.ecr.aws/docker/library, pinned by its
  image index's digest, which is the same one the Docker Hub tag had. The uv stage, an image from another registry, is
  gone: uv 0.13.8 is installed from PyPI with pip, its two linux/arm64 wheels' SHA-256 required and no source build.
  Two tests in tests/test_image.py hold both.
- The agent's preamble (kernel/envelope.py, PREAMBLE), the one agent-facing text this release rewords: the engine
  refuses an action "if it would break one of the engine's rules (its guards)", in place of the term this release
  retires. It is the only change of agent-facing text in the wording pass.
- The project promises nothing; the engine checks. G1–G10 are the guards, and the tagline reads "The agent decides
  *what*; the engine checks *that*." Each guard's title says what it checks: G1 "Cited evidence exists", G6 "A stage
  is done only when its confirmer has confirmed it", G8 "Every event is journaled, hash-chained", and so on.
  - The specification is 0.13.1, an editorial revision: §1.6 is "Guards", its column "Guard", and no rule changes.
  - The concepts page is [Guards](docs/concepts/guards.md), and the glossary defines "guard".
  - The module is `kernel.guards`, and an audit finding's field is `.guard`. Its printed form is unchanged, and no
    stored format changes.
- The scrub check finds a promise word (its PROMISE_PATTERNS: the two retired words, in any form, the word alone) in
  any text the project writes, the packs included. It does not read the legal texts or recorded data: a pack's published scoring
  material, and any .jsonl.
- The fresh-reader docs round:
  - the demo walks to its deliverable, stage by stage, with who types what; a fifth pool user plays the set on;
  - Deploy gives each verification check's command and expected answer, the local route as one block, and the CDK's
    context on every command;
  - CONTRIBUTING gives a short path, and how an accepted pull request lands;
  - the README says what you need, and what this is not;
  - outcome claims are reworded as what is checked or done.
- Deploy keeps the CDK's context in a shell array (`"${ctx[@]}"`), which zsh and bash both split into words, and says
  to run infra's pinned CDK CLI with `npx cdk`.
- CONTRIBUTING's workflow table and the README's known limitations describe the evaluation workflow as it now runs:
  the published register, calibration set and calibration of record, with only a role and the model ids to set.
- The README's known limitations list the base image's open findings from the 2026-12-02 scan on push, by id and
  severity: util-linux (four HIGH, one MEDIUM), shadow and dpkg (MEDIUM), libzstd (LOW) and openssl (not yet rated).
  They say which Debian has fixed and which it has not.
- CONTRIBUTING's short path is the plain one: fork, branch, the checks, a pull request, review and merge.
- [State and memory](docs/architecture/state-and-memory.md): why the kernel keeps its own case and journal instead of
  an agent framework's checkpointer and state, or AgentCore Memory. It gives the requirements, each against the
  public documentation of the versions checked, what overlaps, and the options considered. The docs index,
  Components and Cases and the journal link it.

### The agent on LangChain

- The agent's turn runs on LangChain (`workflow_kernel.kernel.agent`): `create_agent`, built once per kind of model and
  cap, with no checkpointer; the turn's handles in its runtime context and its record in its state; middleware that
  sets the envelope rendered for each model call and the kernel's tool specs, unchanged; one executor that gives the
  engine each call's arguments as sent, one at a time in reply order, and runs no later call after an engine fault;
  the cut step, E6 once, and the cap of 20 steps (`ModelCallLimitMiddleware`). `run_turn` keeps its signature and its
  result. A scripted model of the kernel's port runs as a LangChain chat model over the same port.
- The agent's model, on the host and in the evaluation, is LangChain's `ChatBedrockConverse` on ConverseStream
  (`adapters/bedrock_chat.py`), with `output_version="v1"`, no cache, the per-step output cap, and the evaluation's
  pinned reasoning (none on the host). Retries are configured as the adapter's were: a throttle, matched without
  regard to case, retried up to four times after 1, 2, 4 and 8 s, never once text has gone out, never a timeout, with
  the same retry, timeout and failure events. A provider's failure becomes the kernel's `ProviderError` by its type
  (botocore's errors, its transport's, and a stream cut before `messageStop`); anything else propagates unchanged.
  The judge and the simulators stay on `adapters/bedrock.py`.
- Prompt caching: LangChain's Bedrock prompt-caching middleware (TTL 5 minutes) adds a point after the tools and one
  on the last message, beside the kernel's two after the map and the active stage; a model it can't cache is refused,
  never run uncached. The evaluation's manifest records it (`cache_middleware` in the agent's entry).
- The act's cap applies to each model call and each retry (`ActCap`): no step starts with less than 60 s left, each
  attempt's client is bounded by what is left, and a call that runs into the cap is the cap. The host's agent is built
  with no client; each model call gets its own from the act's session. `Capped` is retired.
- The host, the local host and the batch command refuse at start an environment that breaks LangChain or traces the
  agent (`LANGCHAIN_TRACING`, `LANGCHAIN_HANDLER`; `LANGSMITH_TRACING`, `LANGSMITH_TRACING_V2` or
  `LANGCHAIN_TRACING_V2` set to true), and an agent model id that is an application inference profile ARN. Every turn
  runs with tracing off. `langchain_aws`'s logger is pinned to WARNING.
- What the agent sees or the record holds differently:
  - a tool input cut short or no JSON object is refused by the engine on its shape, recorded as sent, and the turn
    goes on (before, the step failed as a provider error);
  - in a reply with invalid and valid calls, the invalid ones are refused first, then the valid ones applied, each
    group in reply order;
  - a stream without `messageStop` is a provider failure (before, a partial reply with no stop reason), and so is a
    response LangChain can't read, any error raised in its readers of a response: a stream event or block of an
    unknown type, a missing key, a value of the wrong type (before, ignored or defaulted);
  - a blank assistant text is sent back as "." (before, "(no text)"); a signed reasoning block that streamed no text
    is sent back with an empty text; an unsigned reasoning block is not carried back, and a `reasoningText: {}` block
    is dropped as the reply is read;
  - the process's boto3 clients carry LangChain's User-Agent tag.
- `tools/replay.py` replays a stored batch on the recorded replies, on `ChatBedrockConverse` over a stub serving them
  as Converse and as ConverseStream, each beside the previous turn loop and adapter on the same input; it runs the
  synthetic malformed-input replay and response parity. `tools/request_parity.py` keeps the previous turn loop for
  the lockstep, as a pytest plugin over the clause suite, and the semantic diff of each Converse request.
- Dependencies: `langchain`, `langchain-core`, `langgraph` and `langchain-aws`, pinned exactly in the `bedrock`, `host`
  and `dev` extras, 30 packages more in the lock, each listed in THIRD-PARTY-LICENSES; the import contract confines
  them to the kernel's agent package and the Bedrock chat adapter.

### The demo: the new beans have arrived

- A pack's judge is optional to load and required to evaluate: an index with no judge loads, and the evaluation
  refuses it before anything runs ("judge {guidance, class_gates} is required to evaluate").
- The demo's pack, at the repository's root (`demo/`). A café's new coffee has arrived: the head barista gets it
  tasting right, and the café owner sets its price and orders more. One method, `new_beans`, in three stages, with two
  in-process fixtures (the roaster and the café's back office) that serve no calendar date. Its documents are rendered
  for the day they are used (`demo/render.py`), so the case runs on any day. Its tests walk the case to its delivery
  and play the README's refusal table, one test per row, on two days. The boundary, docs and scrub checks read it as
  a pack, and the mutation check's copy holds it.
- The image serves the demo's pack and its set (`WORKFLOW_KERNEL_SET=/app/pack/sets/new-beans`); the dev pack is the
  evaluation's alone. The image's test reads the served set from the Dockerfile, and requires each document the
  set's schedule names. The Dockerfile and .dockerignore are exempt from the boundary check's terms rule, since they
  name the default pack's files.
- The README is rewritten for a first-time reader: what it is for, how it works, the demo's example and what the engine
  refuses, what's in the box, and how to get started. Its known limitations move to `docs/limitations.md`; Before
  production stays, and Hardening gains its items' detail. The repository map moves to CONTRIBUTING, and the
  overview gains the diagram. Try the demo walks the demo's case with two people.

### The terminal client: plain messages, and a turn condensed

- A plain line is a message. An action starts with a slash (`/open`, `/join`, `/bind`, `/unbind`, `/bring`, `/confirm`,
  `/decline`, `/approve`, `/refuse`, `/read`, `/events`, `/status`, `/show`, `/help`, `/quit`), and each sends what
  its command sent before. `/say <text>` sends a message that starts with a slash. An unknown action is a usage and is
  never sent, and a line that is only quit, exit, help or status is not sent either: the client asks whether its
  slash command was meant.
- A turn's events are condensed by default, mechanically: one line per stage the turn touched, counting its events by
  kind in journal order, each item cut to 40 characters, then a line for the events of no stage. Shown in full:
  another member's message with its speaker, a question with its role, a held call with its request (once, then a
  one-line reminder), a stage put up for confirmation with a review table of its values (whole) and what each cites,
  a member's decline or refusal, a delivery and its stamp, and every refusal or error. The message this terminal has
  just posted is counted, not shown again.
- `/show changes` shows the last turn's events one by one, and `/show <call>` a held call's request; `--verbose` shows
  every event as its own line, as before. The client still reads only the events and fields the host already sent.

