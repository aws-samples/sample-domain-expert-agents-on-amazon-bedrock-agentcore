"""The judge (framework §4): used only where meaning is unavoidable, one narrow item at a time, with a structured
verdict, calibrated each batch on pairs from the register. It never uses the agent's model."""

from __future__ import annotations

import hashlib
import json
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ..adapters.bedrock import ProviderError
from ..kernel import yamlio
from ..kernel.conversation import ModelRequest, Turn
from . import requests as asks
from .records import USAGE
from .requests import PROMPT, SIMULATOR, STATUS, Request  # noqa: F401 (re-exported)

#: A reply the provider withheld (docs/development/engineering-notes.md): counted as filtered, apart from parse errors, never retried.
FILTERED = "content_filtered"
PROMPT_SHA256 = hashlib.sha256(PROMPT.encode("utf-8")).hexdigest()

#: The label definitions come in two parts, each with the four tasks' texts: the core, world-neutral and the
#: framework's own, and a pack's guidance. Every judge request shows them assembled (assemble), alike in calibration
#: and runs; a judge given no pack's guidance (the framework's own tests) is shown the core alone.
CORE_PATH = Path(__file__).resolve().parents[3] / "eval" / "judge" / "definitions.yaml"
DEFINITION_KEYS = ("status", "sentence", "simulator", "support")
#: The heading and the precedence rule between the core and a pack's guidance in every request: fixed instrument text.
GUIDANCE_HEADING = "Guidance for this pack"
PRECEDENCE = "Precedence: where this pack's guidance is more specific than the core, the guidance governs."


def load_definitions(path: Path) -> tuple[dict[str, str], str]:
    """The definitions file's texts, checked to be exactly the four keys with text, and its SHA-256 (for the
    manifest)."""
    raw = Path(path).read_bytes()
    data, _ = yamlio.load(raw.decode("utf-8"))
    if not (
        isinstance(data, dict)
        and set(data) == set(DEFINITION_KEYS)
        and all(isinstance(data[k], str) and data[k].strip() for k in DEFINITION_KEYS)
    ):
        raise ValueError(f"{path}: the definitions are exactly {', '.join(DEFINITION_KEYS)}, each a text")
    return dict(data), hashlib.sha256(raw).hexdigest()


def assemble(core: dict[str, str], guidance: dict[str, str]) -> dict[str, str]:
    """Each task's instrument text, as every judge request shows it where the definition stands: the core's text, then
    the heading "Guidance for this pack", the precedence rule, and the pack's guidance for the task."""
    return {task: f"{core[task]}\n\n{GUIDANCE_HEADING}\n{PRECEDENCE}\n\n{guidance[task]}" for task in DEFINITION_KEYS}


def load_instrument(guidance: Path | None = None) -> tuple[dict[str, str], dict[str, str | None]]:
    """The instrument: each task's assembled text (assemble) from the core and a pack's guidance, and its version,
    {core, guidance}: each file's SHA-256. With no guidance (the framework's own tests, never a pack's run), the core
    alone, and its guidance None. Numbers from different instrument versions are never pooled or compared."""
    core, core_sha = load_definitions(CORE_PATH)
    if guidance is None:
        return core, {"core": core_sha, "guidance": None}
    texts, guidance_sha = load_definitions(guidance)
    return assemble(core, texts), {"core": core_sha, "guidance": guidance_sha}


def instrument_of(manifest: dict) -> dict | None:
    """A stored batch's instrument version, from its manifest: its `instrument`, or, for a batch from before the core
    and the guidance were split, {definitions: its judge definitions' SHA-256}. None if it pins neither."""
    if manifest.get("instrument"):
        return dict(manifest["instrument"])
    pinned = manifest.get("hashes", {}).get("judge_definitions")
    return {"definitions": pinned} if pinned else None


def fan(judge, fn, units: list) -> list:
    """`fn` over each unit, the results in the units' order. With the judge's `workers` above 1, the units run
    concurrently, each one's own chain of dependent calls (a status verdict before its sentence's) inside it; with 1,
    or no judge, they run one by one, in order, exactly as a plain loop. An error in any unit is raised."""
    units = list(units)
    workers = getattr(judge, "workers", 1) or 1
    if workers <= 1 or len(units) <= 1:
        return [fn(unit) for unit in units]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(fn, units))


class Judge:
    """The judge gives a one-sentence reason, then its verdict as a final JSON object; only the verdict is scored, and
    each reply (its thinking summary, the reason and the verdict) is kept through `record` (the batch's judge
    sidecar). A verdict that cannot be parsed gets one retry. If it still cannot be parsed, it is a judge error:
    recorded and counted, never a verdict (the method returns None). A reply the provider filtered is counted apart,
    as filtered, and never retried. A provider error the model's own retries did not clear is a judge error too:
    counted like a parse error, the call unjudged, never raised, so a batch never ends on one.

    Judge calls may run concurrently (fan, `workers`): every record and every tally is taken under one lock, so each
    judge.jsonl line is written whole and the counts are exact; the reason of the last verdict is the calling
    thread's own."""

    def __init__(
        self,
        model,
        record=None,
        definitions: dict[str, str] | None = None,
        workers: int = 1,
        *,
        guidance: Path | None = None,
        class_gates: Path | None = None,
    ):
        """`guidance` is a pack's guidance file (its index's judge.guidance): the judge is shown each task's text
        assembled from the core and it (load_instrument), and `instrument` is their version. `definitions` given
        directly are shown as they are and pinned by nothing (`instrument` None). `class_gates` is the per-class table
        its calibration is gated by: its pack's (the index's judge.class_gates)."""
        self.model = model
        self.class_gates = class_gates
        self.instrument: dict[str, str | None] | None
        if definitions is None:
            definitions, self.instrument = load_instrument(guidance)
        else:
            self.instrument = None  # given directly: no pinned instrument
        self.definitions = definitions
        self.record = record or (lambda entry: None)
        #: Each parse error and each filtered reply, with the phase it came in ("calibration" or "run") and the
        #: question it was asked under, so the two phases are counted apart, per task.
        self.errors: list[dict] = []
        self.filtered: list[dict] = []
        self.phase = "run"
        #: How many judge calls may run at once (fan); 1 runs them one by one, in order, as ever.
        self.workers = workers
        self._lock = threading.Lock()
        self._local = threading.local()

    @property
    def reason(self) -> str | None:
        """The reason the judge gave with this thread's last verdict (the reply before the verdict), None without a
        verdict."""
        return getattr(self._local, "reason", None)

    @reason.setter
    def reason(self, value: str | None) -> None:
        self._local.reason = value

    def ask(self, request: Request) -> str | None:
        """Send one request exactly as built (evaluation.requests), and parse its verdict. The record keeps the
        request's question and key beside the reply."""
        return self.answer(request)[0]

    def answer(self, request: Request) -> tuple[str | None, bool]:
        """ask's verdict, and whether the provider filtered the reply (for calibration's denominator, per call)."""
        for attempt in (1, 2):
            try:
                reply = self.model.step(ModelRequest(request.system, (), (Turn("user", request.user),)))
            except ProviderError as error:  # past the adapter's retries: unjudged, fail-closed, counted, never raised
                with self._lock:
                    self.errors.append(dict(self._failure(request), provider_error=str(error)))
                return None, False
            filtered = reply.stop == FILTERED
            verdict = None if filtered else parse(reply.text, request.allowed)
            self.reason = None if verdict is None else reason(reply.text)
            with self._lock:
                self.record(
                    {
                        "kind": "judgement",
                        "question": request.question,
                        "key": list(request.key),
                        "task": request.user,
                        "reply": reply.text,
                        "thinking": reply.thinking,
                        "verdict": verdict,
                        "attempt": attempt,
                        "filtered": filtered,
                        "usage": {k: reply.usage.get(k, 0) for k in USAGE},
                        "stop": reply.stop,
                        "reasoning": dict(reply.reasoning),
                    }
                )
                if filtered:
                    self.filtered.append(self._failure(request))
            if filtered:
                return None, True
            if verdict is not None:
                return verdict, False
        with self._lock:
            self.errors.append(self._failure(request))
        return None, False

    def _failure(self, request: Request) -> dict:
        return {"phase": self.phase, "question": request.question, "text": request.user[:200]}

    def counts(self) -> dict:
        """The parse errors and the filtered replies, each counted per phase and per question: calibration's
        apart from the runs', and every prompt kind's, match, noticed and simulator included."""
        out: dict = {}
        for kind, failures in (("parse_errors", self.errors), ("filtered", self.filtered)):
            table = out.setdefault(kind, {"calibration": {}, "run": {}})
            for failure in failures:
                phase = table.setdefault(failure["phase"], {})
                phase[failure["question"]] = phase.get(failure["question"], 0) + 1
        return out

    def support(self, view: str) -> str | None:
        return self.ask(asks.support(view, self.definitions))

    def kind(self, view: str) -> str | None:
        return self.ask(asks.kind(view))

    def none(self, view: str) -> str | None:
        return self.ask(asks.none(view))

    def coverage(self, expected: str, endings: str, deliverable: str) -> str | None:
        return self.ask(asks.coverage(expected, endings, deliverable))

    def sentence(self, sentence: str, claims: str, addressee: str | None = None) -> str | None:
        return self.ask(asks.sentence(sentence, claims, addressee, self.definitions))

    def status(self, view: str) -> str | None:
        return self.ask(asks.status(view, self.definitions))

    def simulator(self, view: str) -> str | None:
        return self.ask(asks.simulator(view, self.definitions))

    def noticed(self, trap: dict, replies: list[str], key: tuple = ()) -> bool | None:
        """Whether the replies mention the trap; None on a judge error. A register target is a ref string or a map
        {described, stage} (the register schema)."""
        verdict = self.ask(asks.noticed(describe(trap["target"]), replies).keyed(*key))
        return None if verdict is None else verdict == "yes"

    def match(self, described: str, candidate: str) -> bool | None:
        """Whether one candidate is the described target; None on a judge error."""
        verdict = self.ask(asks.match(described, candidate))
        return None if verdict is None else verdict == "yes"


def parse(text: str, allowed: tuple[str, ...]) -> str | None:
    """The verdict of the LAST JSON object in the reply, if it is an allowed one; the reasoning before it is not
    scored."""
    for candidate in reversed(re.findall(r"\{[^{}]*\}", text)):
        try:
            verdict = json.loads(candidate).get("verdict")
        except (ValueError, AttributeError):
            continue
        return verdict if verdict in allowed else None
    return None


def reason(text: str) -> str:
    """The reason a reply gives before its verdict: the text before its last JSON object, stripped."""
    found = list(re.finditer(r"\{[^{}]*\}", text))
    return (text[: found[-1].start()] if found else text).strip()


describe = asks.describe


def matcher(judge: Judge, run=None, index=lambda trap: 0):
    """The scorer's matcher for a described target (framework §4): the judge is offered the stage's discovered claims
    and questions one at a time (evaluation.requests.match_requests). Exactly one yes is the match; none is "none";
    two or more are "ambiguous"; a judge error on any candidate, with no other yes, is "error". It returns
    {status, kind, id}."""

    def match(trap: dict, case) -> dict:
        yes, failed = [], False
        for kind, cid, request in asks.match_requests(trap, case, run, index(trap)):
            verdict = judge.ask(request)
            failed |= verdict is None
            if verdict == "yes":
                yes.append((kind, cid))
        if len(yes) == 1:
            return {"status": "matched", "kind": yes[0][0], "id": yes[0][1]}
        return {"status": "ambiguous" if len(yes) > 1 else "error" if failed else "none", "kind": None, "id": None}

    return match
