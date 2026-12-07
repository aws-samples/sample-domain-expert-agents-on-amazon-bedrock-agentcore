# Engineering notes — world-facts

The auditable register of what this implementation relies on from outside it. Only **world-facts** belong here: knowledge about external
systems that is true regardless of any design. A note that cannot be stated without referring to another system's
design does not cross.

## Inference substrate (recorded 2026-11-24)

- Live model runs use Amazon Bedrock, inference only, with the caller's AWS credentials (`--profile` and `--region` on
  the command line).
- Anthropic Sonnet 5 on Bedrock rejects the `temperature` request parameter; omit it.

## Bedrock prompt caching and usage reporting (recorded 2026-11-24)

- Bedrock Converse marks prompt-cache points with an opaque content block, `{"cachePoint": {"type": "default"}}`; the cacheable prefix runs tools → system → messages; at most 4 cache points per request; any change before a point voids every point after it.
- Bedrock reports cache usage separately per call: cache-read and cache-write input tokens alongside ordinary input and output tokens. A cost model therefore needs four price components per model: input, output, cache read, cache write.
- For Anthropic models, cache reads are billed well below the input price and cache writes slightly above it; pin the exact per-million-token prices from the provider's current price list when the price table is written.

## YAML implicit typing (recorded 2026-11-24)

YAML 1.1 loaders implicitly type unquoted scalars: `yes`/`no`/`on`/`off` become booleans, and date-like strings become dates; YAML 1.2 loaders vary in what they still coerce. A loader for a language that does its own typing must therefore read scalars as written and never accept the loader's coercions. In Python, PyYAML's `safe_load` follows YAML 1.1 semantics, and a loader's implicit typing can be disabled by overriding its scalar resolvers so every plain scalar stays a string.

## Canonical serialization under hash chains (recorded 2026-11-24)

A hash chain over serialized events holds only if serialization is canonical and stable across library versions. The classic breakers, true of serialization formats generally: map key order, float representation (1.0 vs 1, exponent form), unicode normalization (NFC vs NFD, especially from macOS filenames), string escaping choices, and trailing newlines. A chain intended to be re-verifiable years later needs its canonical form written down (key ordering, number and string forms, encoding) rather than inherited from whatever the serializer emits today.

## Model-conversation mechanics (recorded 2026-11-24)

- Bedrock Converse requires strictly alternating user/assistant messages; tool results travel back inside a USER message's content blocks; the system prompt is a separate top-level field and tool definitions a separate toolConfig — all of it counts toward input tokens.
- Any content that changes on every request voids every cache point after its position. A clock rendered to the second is the classic case: render time at the coarsest granularity the use allows (hour or day) if it sits anywhere in the cached prefix. Likewise, a tool list is at the very front of the prefix, so any change to the tools voids the entire cache.
- In long multi-session conversations, resending the full history each call makes input tokens the dominant cost, growing with the square of turn count unless the stable prefix is cached or the history is replaced by computed state.
- Models sometimes emit several tool calls in one turn, and sometimes arguments that fail the tool's schema; a harness must handle both without treating either as fatal (validate, refuse with reasons, continue the turn).

## LLM quote reproduction (recorded 2026-11-24)

LLMs asked to quote a passage reproduce it imperfectly surprisingly often: straight quotes become curly (or the reverse), hyphens and dashes swap, whitespace runs collapse, soft hyphens and non-breaking spaces vanish or appear, and obvious typos get silently "fixed". Exact-match verification of a quoted passage therefore fails on text a human reader would call identical. Any system that verifies quotes byte-exactly should expect this failure mode from model-produced citations and decide deliberately how to treat it; any evaluation of citation behaviour should expect near-miss quotes as a distinct, common error class.

## Bedrock model access approval (recorded 2026-11-24)

Bedrock requires a one-time, per-model-family access approval in the console before a model can be invoked in an account. A live call to an unapproved model fails with an access/authorization error that looks like an IAM problem but is not. On such an error, the account's administrator grants access in the console: do not debug credentials or code.

## Bedrock Converse request validation (recorded 2026-11-24)

Converse validates request shape before any model runs, and rejects with a `ParamValidationError` or `ValidationException`:

- `toolConfig.tools` with zero tools (minimum length 1). A request without tools must omit `toolConfig` entirely — observed on the first live call.
- conversely, a request whose messages contain `toolUse` or `toolResult` blocks must carry a `toolConfig`;
- a conversation that does not start with a user message, or two consecutive messages of the same role;
- a text content block whose text is empty or only whitespace.

A fake client that accepts every request hides all four; mirror these rules in it.

## Bedrock Converse: reasoning blocks and output truncation (recorded 2026-11-25)

Documented (Bedrock user guide, "Inference using Converse API"; "Adaptive thinking"): `reasoningContent` is a
content block type in the response message; thinking and its effort are configured through
`additionalModelRequestFields`; when reasoning is returned with a signature, later requests must carry it unchanged.
Observed, eu.anthropic.claude-sonnet-5 in eu-central-1, 2026-11-25 (not stated in the documentation):
- the model returned a `reasoningContent` block although no thinking was requested, on a request asking for many tool
  calls; on trivial prompts it returned text only;
- reasoning tokens count toward `maxTokens` and `outputTokens`;
- when `maxTokens` is reached, `stopReason` is `max_tokens` and only the tool calls completed so far are returned (a
  partly generated call is dropped).
Consequence for a harness: a step that ignores `reasoningContent` and does not check `stopReason` sees a step whose
whole budget went to reasoning as an empty reply with no tool calls.
Documented (Bedrock user guide, "Adaptive thinking", confirmed 2026-11-25): adaptive thinking is ON BY DEFAULT on
Claude 5 and later models, so a request that omits the `thinking` field runs with adaptive thinking. This explains
the observation above. The effort level defaults to `high` on most models (`medium` on Claude Opus 5.5 and Claude
Haiku 5.5). Both are set in `additionalModelRequestFields`: `{"thinking": {"type": "adaptive"}, "output_config":
{"effort": "high"}}`. Setting effort to the model's default behaves exactly as omitting it. Claude 4.x models
(e.g. Haiku 4.5) do not think unless thinking is enabled.
Observed, eu.anthropic.claude-sonnet-5, 2026-11-25, with thinking adaptive and effort high set explicitly: the request
is accepted; on a tool-calling request the response carried one SIGNED reasoning block whose text was EMPTY (only the
signature came back); on a trivial prompt, none. Reasoning tokens therefore cannot be measured from the returned
text. They count inside `outputTokens`, and truncation shows as `stopReason: max_tokens`.

## Long Bedrock calls and client timeouts (recorded 2026-11-25)

botocore's default read timeout is 60 s (botocore 1.44.10, `Config()` with no arguments), and a client created
without a `Config` uses it. A non-streaming Converse call returns only when generation ends: in an evaluation batch a
4096-token Sonnet 5 step took about 40 s, so steps with a much larger output budget can exceed 60 s. A client must set
its read timeout for the longest step it allows, and set its retry behaviour explicitly, since a retried long call is
billed again.

## Claude Opus 5 on Bedrock: content_filtered on "reason step by step" system text (recorded 2026-11-26)

Observed, eu.anthropic.claude-opus-5 in eu-central-1, 2026-11-25/26 (not found in the documentation): a Converse request
whose system text tells the model to "reason step by step" before giving its answer can come back with `stopReason:
content_filtered`, an empty message and 0 output tokens, although the content is benign. In one batch, 66 of 131 such
requests ended this way. In a direct check with one fixed request, the request was filtered 4 times out of 4 with that
sentence in the system text, and answered normally when only that sentence was removed, or when the text was sent
with no system prompt. eu.anthropic.claude-opus-4-7 answered the identical request normally, and a trivial prompt to
Opus 5 was not filtered. Claude 5 models think adaptively by default (see "Bedrock Converse: reasoning blocks"),
so they reason without being asked.
Consequences for a harness: treat `content_filtered` as its own stop reason, never as an unparseable answer, and
count it apart; do not rely on a system instruction to reason step by step in visible text with Claude 5 models;
re-check a model's behaviour on the exact request shape before relying on it as a fallback.

Follow-up, observed 2026-11-26, same region. eu.anthropic.claude-opus-5-5 filtered the same system text 2 times out of 2.
A system text asking instead for a one-sentence reason and then the verdict was not filtered in any of these calls:

| Model | Filtered |
|---|---|
| Opus 5 | 0 of 4 |
| Opus 5.5 | 0 of 4 |
| Sonnet 5.5 | 0 of 2 |
| Haiku 5.5 | 0 of 2 |

Anthropic documents a safety-classifier refusal category `reasoning_extraction` for its Claude 5 models. On its own API
a refusal comes back as stop reason `refusal` with `stop_details`. Through Converse we saw only `content_filtered`,
with no details in the response, so treating this category as the mechanism is an inference.

Follow-up, observed 2026-11-26 in eu-central-1, at scale: in a batch of 3,907 short, benign judge requests to
eu.anthropic.claude-opus-5-5, none of whose system text asked for step-by-step reasoning, 9 came back
`content_filtered` with no output (0.23%). They were long record views and evidence listings. So filtering is rare
but not zero without the triggering sentence, and a harness must still count it apart rather than as a parse error.

## Claude 5.x on Bedrock: availability, thinking display, prices (recorded 2026-11-26)

- **Availability.** When recorded, the EU inference profiles eu.anthropic.claude-opus-5-5, -sonnet-5-5, -haiku-5-5
  and -opus-5 were ACTIVE (`list-inference-profiles` in eu-central-1). Each answered a one-line Converse call.
- **Thinking display.**
  - Documented (Anthropic): on Claude 5.x models the thinking `display` defaults to `"omitted"`, which returns thinking
    blocks with empty text. This explains the earlier observation of a signed reasoning block with no text.
    `display: "summarized"` returns a readable summary. Thinking is billed the same either way.
  - Observed through Converse, with `additionalModelRequestFields: {"thinking": {"type": "adaptive", "display":
    "summarized"}}`: Opus 5.5, Haiku 5.5 and Opus 5 returned readable summary text in `reasoningContent`. Sonnet 5.5
    did not think on trivial prompts (adaptive thinking, so no block came back) and returned a summary when it did
    think.
- **Defaults (documented, Anthropic).**
  - Effort defaults to `medium` on Opus 5.5 and Haiku 5.5, and to `high` on Sonnet 5.5 and Opus 5.
  - Thinking cannot be disabled on Opus 5.5 or Sonnet 5.5.
  - Haiku 5.5 and Sonnet 5.5 reject non-default sampling parameters.
- **Prices.** On-demand, eu-central-1 regional, USD per million tokens. Source: AWS Price List API,
  AmazonBedrockFoundationModels, queried 2026-11-26; the public page to check them against is
  [Amazon Bedrock pricing](https://aws.amazon.com/bedrock/pricing/), and prices change. Re-checked 2026-12-01: the
  cache-read rates follow the published multipliers, 0.05× the input price on Opus 5.5 and Sonnet 5.5 and 0.1× on the
  others, so the Opus 5.5 and Sonnet 5.5 rows are not misprints. The per-model rates themselves were not re-queried.

| Model | Input | Output | Cache read | Cache write |
|---|---|---|---|---|
| Opus 5.5 | 4.40 | 22.00 | 0.22 | 5.50 |
| Opus 5 | 5.50 | 27.50 | 0.55 | 6.875 |
| Sonnet 5.5 | 2.20 | 11.00 | 0.11 | 2.75 |
| Haiku 5.5 | 0.11 | 0.55 | 0.011 | 0.1375 |
| Haiku 4.5 | 1.10 | 5.50 | 0.11 | 1.375 |

## JSON Schemas generated from typed models use $defs and $ref (recorded 2026-11-25)

Pydantic (v2) generates a JSON Schema for a model with nested models by placing each nested model under `$defs` and
referring to it with `$ref` (e.g. `"#/$defs/Inner"`). Python MCP servers commonly derive a tool's input schema from
its typed signature through Pydantic, so their published schemas often contain `$defs`/`$ref` for nested inputs. A
validator that does not resolve `$ref` cannot check such schemas.

## Bedrock Converse tool names (recorded 2026-11-25)

A Converse toolSpec name must match `[a-zA-Z0-9_-]+` and be at most 64 characters, and names must be unique within
one request's tool list. A request that breaks either rule is rejected before any model runs.

## LLM tool arguments: nested objects sent as strings (recorded 2026-11-25)

When a tool parameter's JSON schema admits a string — an untyped parameter, or a union such as object | string —
current LLMs frequently pass a nested object as a JSON-encoded string ("{\"key\": ...}") instead of an object, and
keep doing so even after an error message names the expected fields. Typing such a parameter strictly as an object
(with its properties, where known) largely prevents it. Tool-calling transports such as MCP take a tool's arguments
as a JSON object.

## LLM role-play simulators (recorded 2026-11-24)

Current LLMs playing a scripted person exhibit these failure modes unless each is explicitly forbidden in their instructions — and instructions alone do not fully hold, so an independent per-run check remains necessary:

- asked about something their brief does not cover, they invent plausible specifics (names, figures, dates) rather than say they don't know;
- they volunteer facts they were not asked about;
- over long exchanges they drift out of the persona into the assistant's own voice.

## Sentence splitting: list markers cut off as sentences (recorded 2026-11-29)

The splitter that cuts replies and deliverables into judged sentences (`workflow_kernel.evaluation.evidence.sentences`) cut after
every ".", "!" or "?" followed by a space, and at line breaks. A numbered list's marker therefore became a sentence of
its own: "1. Keep the value." became "1." and "Keep the value.", and the same held for every lettered or roman-numeral
item. Each such fragment went to the status, sentence and reply metrics as if it were a sentence. The splitter now
keeps a list marker or ordinal ("1.", "a)", "iv.") with the item it opens, even on the line before it, and never
returns a fragment without words; `capture` names and counts any judged sentence that holds no word.

No test caught it because none fed the splitter a list. It had no clause test of its own: every test reached it
through replies and deliverables written as plain prose, one or two sentences each, so the shape that live replies
use (numbered and lettered lists) never appeared in the fixtures.

## A transient provider error in a judge call ended a batch (recorded 2026-11-29)

During a batch's scoring, one judge call raised an SSL error from the runtime endpoint ("UNEXPECTED_EOF_WHILE_READING").
The model adapter retried only throttling, so the provider error went up through the judge's fan-out and the
scoring, and ended the batch after all its runs had completed, before its report was written. Now the judge's model
alone retries a connection-level failure (SSL, a connection closed or reset, the endpoint unreachable) with the
throttle's bounded backoff, each attempt logged in judge.jsonl; read timeouts stay unretried. A provider error that
survives the retries leaves the call unjudged under R6, counted like a parse error, and never raised.

No test caught it because none drove a transient, non-throttling provider error through the judge: the adapter's
tests raised throttles and timeouts, and every judge in the evaluation tests was a scripted or fake model that never
raised, so the path from a provider error in a judge call up through the fan-out was never exercised.

A batch that ended so is re-scored without re-running it: `workflow-kernel-eval score` (framework §2, Re-score). Each
run now writes its record, run.json, before scoring; for a batch that predates it, the runs' records are rebuilt from
their journals and sidecars, each ending derived from those files with its evidence, or "unknown" where they show none.

## LangSmith reads its environment once (recorded 2026-12-02)

langsmith 0.16.5 caches each environment variable it reads on first use (`langsmith.utils.get_env_var`, an
`lru_cache`), so a tracing variable set later in the same process is not seen. Tracing set off for a call
(`tracing_context(enabled=False)`) holds whatever the environment says. A test that sets a tracing variable has to
clear that cache (`get_env_var.cache_clear()`) before and after, or it tests nothing.

## LangChain agents: tool calls, retries and callbacks (recorded 2026-12-02)

langchain 1.5.2, langgraph 1.2.25, langchain-core 1.8.5:

- `create_agent` runs each tool call of a reply as its own task in one graph step, in parallel unless the invoke's
  config sets `max_concurrency=1`, which runs them in reply order under `invoke`. Every task of a step reads the same
  state, so an update one call makes to the graph's state is not seen by the next call of the same reply.
- `ModelRetryMiddleware` retries twice by default, with jitter; each retry waits `initial_delay * backoff_factor **
  retry_number` seconds (0-indexed), capped at `max_delay`. An exception its `retry_on` refuses is raised at once;
  `on_failure="error"` raises the last one once the retries are spent. Its wait is `time.sleep` in
  `langchain.agents.middleware.model_retry`.
- A callback handler with `raise_error = True` stops the run with the exception it raised, the same object; the
  callback manager logs one WARNING line for it first.
- A chat model's `cache` set to `False` is never served from a global LLM cache (`set_llm_cache`).

## LangChain's Bedrock Converse model (recorded 2026-12-02)

langchain-aws 1.10.0, `ChatBedrockConverse`:

- Built without a `bedrock_client`, it makes one (Bedrock's control plane) from the default credential chain, and it
  calls it at construction for a model id that is an application inference profile ARN.
- Not streamed, it puts each `toolUse.input` into the message's `tool_calls[].args`, so an input that is no JSON
  object fails the message's validation (pydantic). Streamed, each call's raw input string arrives in
  `tool_call_chunks`; the parsed `tool_calls` repair a cut input.
- A signed reasoning block that streamed no text is sent back with `"text": ""` beside its signature; an unsigned
  block is read but not sent back, and a `reasoningText: {}` block is dropped as the reply is read.
- `BedrockPromptCachingMiddleware` adds a cache point after the tools and one on the last message, and fits manual
  `cachePoint` blocks in the system prompt into Converse's four. With its default `unsupported_model_behavior="warn"`,
  a model it can't cache (not a `ChatBedrockConverse`, or an id without "anthropic" or "amazon.nova") runs uncached
  after a warning; `"raise"` refuses it.
- Importing `langchain_aws` wraps boto3's client factories to add a `x-client-framework:langchain-aws` User-Agent tag
  to every client the process makes, and, with `LANGCHAIN_AWS_DEBUG` set, adds a DEBUG stream handler to its logger.
  Importing `langchain_aws.middleware` loads its AgentCore toolkits (`bedrock_agentcore`).
- A stream that ends without `messageStop` raises `ConnectionError`. A response it can't read raises from its two
  readers, `_parse_response` (Converse) and `_parse_stream_event` (each ConverseStream event), or the helpers below
  them: `ValueError` for a reply without `output` or a stream event or block of an unknown type, `KeyError` for a
  missing key (`contentBlockIndex`, `usage`), `AttributeError` for an event that is no map, and `TypeError` for a
  usage counted in strings. A request it can't convert raises `ValueError` from `_lc_content_to_bedrock`, and a
  `messageStop` that is no map raises `AttributeError` in its stream loop (`_stream`): neither through those readers.
