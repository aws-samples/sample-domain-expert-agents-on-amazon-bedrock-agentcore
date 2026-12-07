"""The proof, on stored runs and offline, that the agent's turn on LangChain does what the reference loop did.

`replay`: each run of a stored batch replayed on three paths, the simulator and the clock from the run's sidecar:
  (a) the recorded replies through the kernel's port (ReplayModel, as PortChatModel);
  (b) ChatBedrockConverse over a stub client serving each recorded agent reply as Converse;
  (c) as (b), as ConverseStream.
  Each run must end on its stored journal hash, and its sidecar must equal the stored one, entry by entry. A spy
  counts BedrockModel.step (never called) and the LangChain model's calls. Every agent turn runs in lockstep with
  today's loop (tools/request_parity.py), and on (b) and (c) every Converse request is diffed with today's
  to_converse of the same step (the semantic diff).
`malformed`: a synthetic run whose replies hold a cut tool input, a non-object input and a valid call, run live on the
  new path over a stub ConverseStream, then replayed through (a), (b) and (c): the same journal hash and sidecar each
  time, the calls as sent, and the record-shape and request-shape rates counting each call once.
`parity`: each stored agent reply rebuilt as Converse and as ConverseStream, read through kernel.agent.replies and
  compared with today's from_converse; and a synthetic corpus of reply shapes, with and without cacheDetails.

Run (no AWS call, no credentials; outputs under OUT, numbers on stdout as JSON):
  uv run python tools/replay.py replay BATCH --pack eval/packs/synthetic \\
      --set eval/packs/synthetic/sets/development --out /private/tmp/wk-lc-replay
  uv run python tools/replay.py malformed --out /private/tmp/wk-lc-replay
  uv run python tools/replay.py parity BATCH
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import shutil
import sys
from collections import Counter
from dataclasses import replace
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import request_parity  # noqa: E402

from workflow_kernel.adapters import bedrock_chat  # noqa: E402
from workflow_kernel.adapters.bedrock import BedrockModel, from_converse  # noqa: E402
from workflow_kernel.evaluation.records import (  # noqa: E402
    RecordingClock,
    RecordingModel,
    ReplayClock,
    ReplayModel,
    Sidecar,
)

PATHS = ("a", "b", "c")
REGION = "eu-central-1"


# --------------------------------------------------------------------------- recorded replies as Converse


def reasoning_blocks(reasoning: dict) -> list[dict]:
    """Blocks with the recorded counts: redacted ones first, then signed, then unsigned; the characters in the first
    text block (the record keeps the count alone)."""
    n, redacted, signed = reasoning.get("blocks", 0), reasoning.get("redacted", 0), reasoning.get("signed", 0)
    chars = reasoning.get("chars", 0)
    out: list[dict] = []
    for i in range(n):
        if i < redacted:
            out.append({"reasoningContent": {"redactedContent": b"redacted"}})
            continue
        text = {"text": "r" * chars if i == redacted else ""}
        if i < redacted + signed:
            text["signature"] = f"signature-{i}"
        out.append({"reasoningContent": {"reasoningText": text}})
    return out


def response_of(entry: dict) -> dict:
    """A recorded model call as the Converse response that gives it."""
    content = reasoning_blocks(entry.get("reasoning") or {})
    if entry.get("text"):
        content.append({"text": entry["text"]})
    for call in entry.get("calls", []):
        content.append({"toolUse": {"toolUseId": call["id"], "name": call["name"], "input": call["arguments"]}})
    usage = entry.get("usage") or {}
    response = {
        "output": {"message": {"role": "assistant", "content": content}},
        "stopReason": entry.get("stop"),
        "usage": {
            "inputTokens": usage.get("input", 0),
            "outputTokens": usage.get("output", 0),
            "cacheReadInputTokens": usage.get("cache_read", 0),
            "cacheWriteInputTokens": usage.get("cache_write", 0),
            "totalTokens": sum(usage.get(k, 0) or 0 for k in ("input", "output", "cache_read", "cache_write")),
        },
    }
    if entry.get("latency_ms") is not None:
        response["metrics"] = {"latencyMs": entry["latency_ms"]}
    return response


def stream_of(response: dict) -> list[dict]:
    """A Converse response as the ConverseStream events that give it; a tool input as the string it was sent as (a
    raw string as it is: a cut input stays cut)."""
    events: list[dict] = [{"messageStart": {"role": "assistant"}}]
    for i, block in enumerate(response["output"]["message"]["content"]):
        if "reasoningContent" in block:
            reasoning = block["reasoningContent"]
            if "redactedContent" in reasoning:
                events.append(_delta(i, {"reasoningContent": {"redactedContent": reasoning["redactedContent"]}}))
            else:
                text = reasoning.get("reasoningText", {})
                if text.get("text"):
                    events.append(_delta(i, {"reasoningContent": {"text": text["text"]}}))
                if "signature" in text:
                    events.append(_delta(i, {"reasoningContent": {"signature": text["signature"]}}))
        elif "text" in block:
            events.append(_delta(i, {"text": block["text"]}))
        else:
            use = block["toolUse"]
            start = {"toolUse": {"toolUseId": use["toolUseId"], "name": use["name"]}}
            events.append({"contentBlockStart": {"contentBlockIndex": i, "start": start}})
            raw = use["input"] if isinstance(use["input"], str) else json.dumps(use["input"], ensure_ascii=False)
            events.append(_delta(i, {"toolUse": {"input": raw}}))
        events.append({"contentBlockStop": {"contentBlockIndex": i}})
    events.append({"messageStop": {"stopReason": response["stopReason"]}})
    metadata: dict[str, Any] = {"usage": response["usage"]}
    if "metrics" in response:
        metadata["metrics"] = response["metrics"]
    return events + [{"metadata": metadata}]


def _delta(index: int, delta: dict) -> dict:
    return {"contentBlockDelta": {"contentBlockIndex": index, "delta": delta}}


class Served:
    """Today's adapter's reading of each response the stub serves (from_converse), in order: the reference's model on
    (b) and (c), so both loops read the same replies, the reasoning blocks to carry back included."""

    def __init__(self, responses: list[dict]):
        self.replies = [from_converse(copy.deepcopy(r)) for r in responses]

    def step(self, request: Any) -> Any:
        if not self.replies:
            raise RuntimeError("the reference ran past the recorded replies")
        return self.replies.pop(0)


class Stub:
    """A bedrock-runtime client serving recorded replies in order, as Converse or as ConverseStream; each request
    it is sent kept for the semantic diff."""

    def __init__(self, responses: list[dict]):
        self.responses, self.requests = list(responses), []
        events = type("Events", (), {"register": staticmethod(lambda *args, **kwargs: None)})()
        self.meta = type("Meta", (), {"region_name": REGION, "events": events})()

    def _next(self, kwargs: dict) -> dict:
        self.requests.append(copy.deepcopy(kwargs))
        if not self.responses:
            raise RuntimeError("the stub ran past the recorded replies")
        return copy.deepcopy(self.responses.pop(0))

    def converse(self, **kwargs: Any) -> dict:
        return self._next(kwargs)

    def converse_stream(self, **kwargs: Any) -> dict:
        return {"stream": iter(stream_of(self._next(kwargs)))}


def chat_on(stub: Stub, path: str, model: dict) -> Any:
    """The Bedrock chat agent over the stub: on Converse for (b), on ConverseStream for (c)."""
    chat = bedrock_chat.chat_agent(
        stub,
        model["model"],
        region=REGION,
        max_tokens=model.get("max_tokens", 16384),
        additional=model.get("additional"),
    )
    if path == "b":
        chat = replace(chat, model=chat.model.model_copy(update={"streaming": False}))
    return chat


# --------------------------------------------------------------------------- one turn's spies


class Spies:
    """BedrockModel.step and the LangChain model's own calls, counted while a replay runs."""

    def __init__(self):
        self.bedrock_steps = self.chat_calls = 0

    def __enter__(self) -> Spies:
        from langchain_aws import ChatBedrockConverse

        self._step, self._generate, self._stream = BedrockModel.step, ChatBedrockConverse._generate, None
        self._stream = ChatBedrockConverse._stream
        spies = self

        def step(model: Any, request: Any) -> Any:
            spies.bedrock_steps += 1
            return spies._step(model, request)

        def generate(model: Any, *args: Any, **kwargs: Any) -> Any:
            spies.chat_calls += 1
            return spies._generate(model, *args, **kwargs)

        def stream(model: Any, *args: Any, **kwargs: Any) -> Any:
            spies.chat_calls += 1
            return spies._stream(model, *args, **kwargs)

        BedrockModel.step = step  # type: ignore[method-assign]
        ChatBedrockConverse._generate = generate  # type: ignore[method-assign]
        ChatBedrockConverse._stream = stream  # type: ignore[method-assign]
        return self

    def __exit__(self, *exc: Any) -> None:
        from langchain_aws import ChatBedrockConverse

        BedrockModel.step = self._step  # type: ignore[method-assign]
        ChatBedrockConverse._generate = self._generate  # type: ignore[method-assign]
        ChatBedrockConverse._stream = self._stream  # type: ignore[method-assign]


class Locked:
    """The act loop's turns in lockstep with today's loop (tools/request_parity.py) while a replay runs; the reference
    reads its own copy of the recorded replies."""

    def __init__(self, reference_model: Any, carried: str = "same"):
        import workflow_kernel.host.acts as acts

        self.acts, self.original = acts, acts.run_turn
        self.lockstep = request_parity.Lockstep(self.original, lambda model: (reference_model, None), carried)

    def __enter__(self) -> request_parity.Lockstep:
        self.acts.run_turn = self.lockstep.run_turn  # type: ignore[assignment]
        return self.lockstep

    def __exit__(self, *exc: Any) -> None:
        self.acts.run_turn = self.original  # type: ignore[assignment]


def stored(path: Path) -> Sidecar:
    sidecar = Sidecar()
    sidecar.entries = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return sidecar


def journal_hash(lines: list[bytes]) -> str | None:
    return json.loads(lines[-1])["hash"] if lines else None


def first_difference(a: list[dict], b: list[dict]) -> int | None:
    canon = request_parity._canonical
    for i, (x, y) in enumerate(zip(a, b)):
        if canon(x) != canon(y):
            return i
    return None if len(a) == len(b) else min(len(a), len(b))


def semantic(sent: list[dict], today: list[dict]) -> dict:
    """Each Converse request the new path sent against the one today's stack sent for the same step (BedrockModel's
    to_converse, over the same stub): the listed differences counted, any other named."""
    listed: Counter[str] = Counter()
    others: list[str] = []
    if len(sent) != len(today):
        others.append(f"{len(sent)} requests sent against {len(today)} today")
    for i, (mine, theirs) in enumerate(zip(sent, today)):
        found, unexpected = request_parity.semantic_diff(mine, theirs)
        listed.update(found)
        others += [f"step {i + 1}: {key}" for key in unexpected]
    return {"steps": len(sent), "listed": dict(listed), "unexpected": others}


# --------------------------------------------------------------------------- replay


class Today:
    """The reference loop (tools/request_parity.py: the kernel's turn loop from before the agent moved to LangChain, its
    text pinned) as the act loop's turn while a replay runs."""

    def __enter__(self) -> None:
        import workflow_kernel.host.acts as acts

        self.acts, self.original = acts, acts.run_turn
        acts.run_turn = request_parity.run_turn  # type: ignore[assignment]

    def __exit__(self, *exc: Any) -> None:
        self.acts.run_turn = self.original  # type: ignore[assignment]


def _agent(path: str, stack: str, before: Sidecar, sidecar: Sidecar, model: dict, prices: Any) -> tuple[Any, Any]:
    """The agent for one path on one stack, recorded in `sidecar`, and the stub it reads (None on (a))."""
    from workflow_kernel.evaluation.batch import recorded

    if path == "a":
        return recorded(ReplayModel(before, "agent"), sidecar, model["model"], prices), None
    stub = Stub([response_of(e) for e in before.of("model_call", "agent")])
    if stack == "new":
        return recorded(chat_on(stub, path, model), sidecar, model["model"], prices), stub
    options = {"max_tokens": model.get("max_tokens", 16384), "additional": model.get("additional")}
    port = BedrockModel(stub, model["model"], sleep=lambda seconds: None, **options)
    if path == "c":
        port = port.streaming(lambda text: None)
    return RecordingModel(port, sidecar, "agent", model_id=model["model"], prices=prices), stub


def _once(run: Path, pack: Any, methods_root: Path, manifest: dict, path: str, stack: str, out: Path) -> dict:
    """One stored run replayed on one path, on the new stack or today's: its journal, sidecar, requests and spies."""
    from workflow_kernel.adapters.files import FileStore
    from workflow_kernel.evaluation.batch import _meter
    from workflow_kernel.evaluation.runner import Caps, Runner
    from workflow_kernel.evaluation.simulators import ModelSimulator
    from workflow_kernel.packs import targets as bind_targets

    before = stored(run / "sidecar.jsonl")
    models, prices = manifest["models"], manifest.get("prices")
    folder = out / f"{path}-{stack}" / run.name
    shutil.rmtree(folder, ignore_errors=True)
    sidecar = Sidecar(folder / "sidecar.jsonl")
    agent, stub = _agent(path, stack, before, sidecar, models["agent"], prices)
    simulator = RecordingModel(
        ReplayModel(before, "simulator"), sidecar, "simulator", model_id=models["simulator"]["model"], prices=prices
    )
    store = FileStore(folder / "case")
    runner = Runner(
        pack,
        methods_root,
        agent,
        ModelSimulator(simulator, pack.briefs),
        store=store,
        clock=RecordingClock(ReplayClock(before), sidecar),
        targets=bind_targets(pack),
        caps=Caps(**manifest["caps"]),
        observer=sidecar.observer(),
        set_date=lambda date: None,
        meter=_meter(sidecar),
    )
    lockstep = None
    with Spies() as spies:
        if stack == "today":
            with Today():
                result = runner.run()
        else:
            reference = ReplayModel(before, "agent") if path == "a" else Served(stub.responses if stub else [])
            with Locked(reference, "same" if path == "a" else "count") as lockstep:
                result = runner.run()
    return {
        "ended": result.ended,
        "lines": list(store.lines()),
        "sidecar": sidecar,
        "bytes": (folder / "sidecar.jsonl").read_bytes(),
        "sent": stub.requests if stub else [],
        "spies": {"BedrockModel.step": spies.bedrock_steps, "ChatBedrockConverse calls": spies.chat_calls},
        "lockstep": lockstep.summary() if lockstep else None,
    }


def replay_run(run: Path, pack: Any, methods_root: Path, manifest: dict, path: str, out: Path) -> dict:
    """One stored run on one path, on the new stack and on today's: each journal against the stored hash, the new
    sidecar against today's byte for byte and against the stored one field by field, the lockstep, the diff."""
    before = stored(run / "sidecar.jsonl")
    want = [line.encode() for line in (run / "case" / "journal.jsonl").read_text(encoding="utf-8").splitlines()]
    new = _once(run, pack, methods_root, manifest, path, "new", out)
    today = _once(run, pack, methods_root, manifest, path, "today", out)
    entry: dict[str, Any] = {
        "run": run.name,
        "path": path,
        "ended": new["ended"],
        "journal": {
            "stored": journal_hash(want),
            "new": journal_hash(new["lines"]),
            "today": journal_hash(today["lines"]),
            "equal": new["lines"] == want == today["lines"],
            "events": len(new["lines"]),
        },
        "sidecar": {
            "entries": len(new["sidecar"].entries),
            "new_sha256": hashlib.sha256(new["bytes"]).hexdigest(),
            "today_sha256": hashlib.sha256(today["bytes"]).hexdigest(),
            "new_equals_today": new["bytes"] == today["bytes"],
            "against_stored": against(before.entries, new["sidecar"].entries),
        },
        "spies": {"new": new["spies"], "today": today["spies"]},
        "lockstep": new["lockstep"],
    }
    if path != "a":
        entry["semantic_diff"] = semantic(new["sent"], today["sent"])
    return entry


#: What a replay can't give back of a stored sidecar on today's stack either (records.py, unchanged): a reply replayed
#: through ReplayModel has no latency (the entry keeps it beside the usage); and a call's arguments come back with their
#: keys sorted (the sidecar writes them so), which a refusal's reason quotes.
REPLAY_LIMITS = ("latency_ms of a ReplayModel reply", "argument key order quoted in a refusal's reasons")


def against(stored_entries: list[dict], replayed: list[dict]) -> dict:
    """The stored sidecar against a replayed one: entries equal, and each other entry by the field that differs."""
    canon = request_parity._canonical
    fields: Counter[str] = Counter()
    for x, y in zip(stored_entries, replayed):
        if canon(x) != canon(y):
            for key in sorted(set(x) | set(y)):
                if canon(x.get(key)) != canon(y.get(key)):
                    fields[f"{x.get('kind')}.{key}"] += 1
    same = sum(canon(x) == canon(y) for x, y in zip(stored_entries, replayed))
    return {"stored": len(stored_entries), "replayed": len(replayed), "equal": same, "differing": dict(fields)}


def replay(batch: Path, pack_root: Path, set_root: Path, out: Path, paths: tuple[str, ...]) -> dict:
    from workflow_kernel.packs import pack as packs

    manifest = json.loads((batch / "manifest.json").read_text(encoding="utf-8"))
    index, problems = packs.load_index(pack_root)
    pack, more = packs.load(set_root, index=index) if index is not None else (None, [])
    if pack is None or problems or more:
        return {"invalid": problems + more}
    unpinned = {k: v for k, v in pack.hashes.items() if manifest["hashes"].get(k) != v}
    if unpinned:
        return {"invalid": [f"the pack's {k} is not the batch's" for k in unpinned]}
    runs = sorted((p for p in batch.glob("run-*") if (p / "sidecar.jsonl").is_file()), key=lambda p: int(p.name[4:]))
    results = [replay_run(run, pack, Path(index.methods_root), manifest, path, out) for path in paths for run in runs]
    return {
        "batch": str(batch),
        "paths": list(paths),
        "replay_limits": list(REPLAY_LIMITS),
        "runs": results,
        "passed": all(_passed(r) for r in results),
    }


def _passed(r: dict) -> bool:
    ok = r["journal"]["equal"] and r["sidecar"]["new_equals_today"]
    ok = ok and r["spies"]["new"]["BedrockModel.step"] == 0
    ok = ok and not r["lockstep"]["failures"] and not r["lockstep"]["excluded"]
    if "semantic_diff" in r:
        ok = ok and not r["semantic_diff"]["unexpected"]
    return ok


# --------------------------------------------------------------------------- the synthetic malformed-input run

MALFORMED_MODEL = {"model": "eu.anthropic.claude-sonnet-5-5", "max_tokens": 16384}


def malformed_live() -> list[dict]:
    """The synthetic run's agent replies, as ConverseStream gives them: a cut input, a non-object input and a valid
    call in one reply, then the reply."""
    calls = [
        ("t0", "focus", '{"stage": "m.a'),  # cut: the stream ended inside the input
        ("t1", "focus", "[1, 2]"),  # no object
        ("t2", "focus", '{"stage": "m.a"}'),
    ]
    first = [{"messageStart": {"role": "assistant"}}, _delta(0, {"text": "Looking."})]
    for i, (call_id, name, raw) in enumerate(calls, start=1):
        start = {"toolUse": {"toolUseId": call_id, "name": name}}
        first += [
            {"contentBlockStart": {"contentBlockIndex": i, "start": start}},
            _delta(i, {"toolUse": {"input": raw}}),
        ]
        first.append({"contentBlockStop": {"contentBlockIndex": i}})
    usage = {"inputTokens": 100, "outputTokens": 20, "cacheReadInputTokens": 0, "cacheWriteInputTokens": 0}
    first += [{"messageStop": {"stopReason": "tool_use"}}, {"metadata": {"usage": usage, "metrics": {"latencyMs": 9}}}]
    second = [{"messageStart": {"role": "assistant"}}, _delta(0, {"text": "Done."})]
    second += [{"messageStop": {"stopReason": "end_turn"}}, {"metadata": {"usage": usage, "metrics": {"latencyMs": 7}}}]
    return [first, second]


class StreamStub(Stub):
    """A client serving ConverseStream events as they are given (the synthetic live run)."""

    def __init__(self, streams: list[list[dict]]):
        super().__init__([])
        self.streams = list(streams)

    def converse_stream(self, **kwargs: Any) -> dict:
        self.requests.append(copy.deepcopy(kwargs))
        return {"stream": iter(copy.deepcopy(self.streams.pop(0)))}


def _case():
    """The clause suite's case: one method, a member bound, a message posted (tests/clauses/helpers)."""
    sys.path.insert(0, str(ROOT / "tests" / "clauses"))
    from helpers import engine_with_case

    engine = engine_with_case()
    return engine, engine.post("u1", "go on").value


def _turn_on(agent: Any, sidecar: Sidecar, clock: Any) -> tuple[list[bytes], Any]:
    from workflow_kernel.kernel.engine import Engine
    from workflow_kernel.kernel.turns import run_turn

    engine, message = _case()
    start = request_parity.lines_of(engine)
    twin = Engine(request_parity.Lines(start), RecordingClock(clock, sidecar), targets=engine.targets)
    run_turn(twin, agent, message, observer=sidecar.observer())
    return request_parity.lines_of(twin), message


def malformed(out: Path) -> dict:
    """The synthetic run, live on the new path and replayed through (a), (b) and (c)."""
    from workflow_kernel.evaluation.batch import recorded
    from workflow_kernel.evaluation.rates import run_counts
    from workflow_kernel.kernel.journal import Journal

    class Ticks:
        def __init__(self):
            self.n = 0

        def now(self) -> str:
            self.n += 1
            return f"2026-12-02T10:00:{self.n:02d}Z"

    model = MALFORMED_MODEL
    live = Sidecar(out / "malformed" / "live.jsonl")
    (out / "malformed").mkdir(parents=True, exist_ok=True)
    for f in (out / "malformed").glob("*.jsonl"):
        f.unlink()
    chat = bedrock_chat.chat_agent(StreamStub(malformed_live()), model["model"], region=REGION)
    lines, _ = _turn_on(recorded(chat, live, model["model"], None), live, Ticks())
    live = Sidecar(out / "malformed" / "live.jsonl")
    live.entries = [json.loads(x) for x in (out / "malformed" / "live.jsonl").read_text().splitlines()]
    results = {"live": {"journal": journal_hash(lines), "calls": live.of("model_call", "agent")[0]["calls"]}}
    for path in PATHS:
        again = Sidecar(out / "malformed" / f"{path}.jsonl")
        if path == "a":
            agent = recorded(ReplayModel(live, "agent"), again, model["model"], None)
        else:
            agent = recorded(
                chat_on(Stub([response_of(e) for e in live.of("model_call", "agent")]), path, model),
                again,
                model["model"],
                None,
            )
        try:
            replayed, _ = _turn_on(agent, again, ReplayClock(live))
        except Exception as error:  # a path that can't carry the input as it was sent
            results[path] = {"error": f"{type(error).__name__}: {str(error).splitlines()[0]}"}
            continue
        results[path] = {
            "journal": journal_hash(replayed),
            "equal": replayed == lines,
            "sidecar": against(live.entries, again.entries),
        }
    events = Journal(request_parity.Lines(lines)).events()
    counts = run_counts(events, live.entries)
    results["rates"] = {k: counts[k] for k in ("record_shape_refusals", "request_shape_call_failures")}
    refusals = [e for e in live.entries if e["kind"] == "refusal"]
    results["refusals"] = [(e["action"], e["arguments"], e["codes"]) for e in refusals]
    # Section 8, item 3, as ruled: (a) and (c) give the journal and the sidecar back, (a) but for its replay limit;
    # (b), Converse not streamed, can't carry an input that is no object: LangChain's reader of the reply refuses it (a
    # pydantic ValidationError, raised in _parse_response), so the step is a provider failure. Live never takes (b):
    # the host and the evaluation both stream.
    limit = {"model_call.latency_ms"}
    results["passed"] = (
        all(results[p].get("equal") for p in ("a", "c"))
        and set(results["a"]["sidecar"]["differing"]) <= limit
        and not results["c"]["sidecar"]["differing"]
        and results["b"].get("error", "").startswith("ProviderError: ValidationError")
        and results["rates"]["record_shape_refusals"]["n"] == len(results["live"]["calls"])
    )
    return results


# --------------------------------------------------------------------------- response parity


def _read(response: dict, streaming: bool) -> Any:
    from langchain_core.messages import HumanMessage

    from workflow_kernel.kernel.agent.callbacks import RawInput
    from workflow_kernel.kernel.agent.replies import read

    stub = Stub([response])
    model = bedrock_chat.chat_model(stub, MALFORMED_MODEL["model"], region=REGION)
    if not streaming:
        model = model.model_copy(update={"streaming": False})
    inputs = RawInput()
    message = model.invoke([HumanMessage("q")], config={"callbacks": [inputs]})
    return read(message, inputs.raw)


def _fields(reply: Any) -> dict:
    return {
        "text": reply.text,
        "calls": [(c.id, c.name, c.arguments) for c in reply.calls],
        "usage": reply.usage,
        "stop": reply.stop,
        "thinking": reply.thinking,
        "reasoning": reply.reasoning,
        "carried": len(reply.carried),
    }


def _signed(text: str, signature: str = "sig") -> dict:
    return {"reasoningContent": {"reasoningText": {"text": text, "signature": signature}}}


#: The synthetic corpus (section 8, item 6): the reply shapes the recorded runs may not hold.
CORPUS = {
    "signed": [_signed("weighing"), {"text": "noted"}],
    "signed, empty text": [_signed(""), {"text": "noted"}],
    "unsigned": [{"reasoningContent": {"reasoningText": {"text": "loose"}}}, {"text": "noted"}],
    "redacted": [{"reasoningContent": {"redactedContent": b"\x00opaque"}}, {"text": "noted"}],
    "reasoningText {}": [{"reasoningContent": {"reasoningText": {}}}, {"text": "noted"}],
    "interleaved": [_signed("first"), {"text": "a"}, _signed("second", "sig2"), {"text": "b"}],
    "text, toolUse, text": [
        {"text": "before "},
        {"toolUse": {"toolUseId": "t1", "name": "focus", "input": {"stage": "m.a"}}},
        {"text": "after"},
    ],
}
#: Section 6, item 8: a `reasoningText: {}` block is dropped as the reply is read (one block fewer).
LISTED_READ = {"reasoningText {}": {"reasoning", "carried"}}


def parity(batch: Path | None) -> dict:
    checked = same = 0
    differs: list[str] = []
    for sidecar in sorted(batch.glob("run-*/sidecar.jsonl")) if batch else []:
        for entry in stored(sidecar).of("model_call", "agent"):
            response = response_of(entry)
            want = _fields(from_converse(response))
            for streaming in (False, True):
                checked += 1
                got = _fields(_read(response, streaming))
                if got == want:
                    same += 1
                elif len(differs) < 5:
                    differs.append(f"{sidecar.parent.name}: {[k for k in want if got[k] != want[k]]}")
    corpus: dict[str, Any] = {}
    for name, content in CORPUS.items():
        for details in (False, True):
            usage = {"inputTokens": 100, "outputTokens": 20, "cacheReadInputTokens": 70, "cacheWriteInputTokens": 30}
            if details:
                usage["cacheDetails"] = [{"ttl": "5m", "inputTokens": 30}]
            stop = "tool_use" if any("toolUse" in b for b in content) else "end_turn"
            response = {"output": {"message": {"role": "assistant", "content": copy.deepcopy(content)}}}
            response |= {"stopReason": stop, "usage": usage, "metrics": {"latencyMs": 345}}
            want = _fields(from_converse(response))
            for streaming in (False, True):
                got = _fields(_read(response, streaming))
                off = sorted(k for k in want if got[k] != want[k])
                key = f"{name} | {'cacheDetails' if details else 'no cacheDetails'} | {'stream' if streaming else 'converse'}"
                corpus[key] = (
                    "same"
                    if not off
                    else ("listed: " if set(off) <= LISTED_READ.get(name, set()) else "DIFFERS: ") + ", ".join(off)
                )
    unexpected = [k for k, v in corpus.items() if v.startswith("DIFFERS")]
    return {
        "recorded": {"replies": checked // 2, "reads": checked, "same": same, "differs": differs},
        "corpus": corpus,
        "passed": same == checked and not unexpected,
    }


# --------------------------------------------------------------------------- the command line


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="replay", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    commands = parser.add_subparsers(dest="command", required=True)
    one = commands.add_parser("replay")
    one.add_argument("batch", type=Path)
    one.add_argument("--pack", type=Path, required=True)
    one.add_argument("--set", type=Path, required=True)
    one.add_argument("--out", type=Path, required=True)
    one.add_argument("--paths", default="a,b,c")
    bad = commands.add_parser("malformed")
    bad.add_argument("--out", type=Path, required=True)
    same = commands.add_parser("parity")
    same.add_argument("batch", type=Path, nargs="?")
    args = parser.parse_args(argv)
    if args.command == "replay":
        found = replay(args.batch, args.pack, args.set, args.out, tuple(args.paths.split(",")))
    elif args.command == "malformed":
        found = malformed(args.out)
    else:
        found = parity(args.batch)
    print(json.dumps(found, indent=2, ensure_ascii=False, default=str))
    return 0 if found.get("passed") else 1


if __name__ == "__main__":
    sys.exit(main())
