"""The lockstep reference and the semantic diff.

The lockstep. The reference is the kernel's turn loop from before the agent moved to LangChain, kept here as it was
(`run_turn`, `_owned_open_questions` and `_content` below), its text pinned by SHA-256 (REFERENCE_SHA256, checked by
`verbatim`). Each turn the agent takes runs twice in lockstep: on the reference loop, on its own engine, store and
clock forked from the same journal (`fork`), and on the new path, the kernel's LangChain agent. Asserted, each turn:
every step's kernel ModelRequest, and the journal lines the turn appended, byte for byte.
- Scope: the replay paths of tools/replay.py, and every agent turn of the tests a pytest run gives this plugin whose
  model is a pure-list `Scripted` port (a list of replies, or functions of the request alone), so the tests are
  unchanged.
- Excluded, per turn and named in the summary: any other model (a port that advances a clock or gates a thread, a
  live adapter, a recorder); a turn run while `Engine.act` is patched (a test's spy or fault would run twice); a
  clock that is no deterministic one.

The semantic diff. Each Converse request the new path sends is compared with today's `to_converse` of the same step's
kernel request (the stand-in TurnRules records), keys sorted and types kept. The differences listed in advance (section
6, items 6 and 8) are taken out and counted; any other is a failure.

Run: uv run python tools/request_parity.py lockstep [PYTEST ARGS]   (default: tests/clauses)
     uv run python tools/request_parity.py verbatim                 (the reference's text against its pin)
The lockstep prints a JSON summary: turns compared, steps compared, failures, and each exclusion by test and reason.
"""

from __future__ import annotations

import copy
import hashlib
import inspect
import json
import sys
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from workflow_kernel.kernel import envelope  # noqa: E402
from workflow_kernel.kernel.conversation import ToolResult, Turn  # noqa: E402
from workflow_kernel.kernel.engine import Engine, Outcome  # noqa: E402
from workflow_kernel.kernel.ports import Model  # noqa: E402
from workflow_kernel.kernel.turns import ANSWERS, CUT, TRUNCATION_POLICIES, TurnResult  # noqa: E402

#: The reference loop's text, pinned: the SHA-256 of `run_turn`, `_owned_open_questions` and `_content` below, each as
#: inspect.getsource gives it, with each line's trailing whitespace stripped, joined by one blank line (reference_source).
REFERENCE_SHA256 = "248c5e73f7be363144c5211a274ec604aa9d23265e711771d4f950f0b5b6bcba"


# ---------------------------------------------- the reference: the turn loop from before the agent moved to LangChain


def run_turn(
    engine: Engine,
    model: Model,
    message_id: str | None = None,
    *,
    document: str | None = None,
    answer: int | None = None,
    cap: int = 20,
    observer: Callable[[dict], None] | None = None,
    on_truncation: str = "end",
) -> TurnResult:
    """A turn opened by one act of a member (§1.5): a message, a document the member brought (its latest version),
    or an answer (`answer`, the journal position of a confirmation, a decline, an approval or a refusal). The member
    who acted is the speaker. E6 follows a message only, as the specification says.

    A step the provider cut at its output cap is never a silent reply. Its completed tool calls are applied and the
    turn goes on; with none, `on_truncation` decides (TRUNCATION_POLICIES). Any text it got out is kept as what the
    agent said, and the reply record says it was cut (its last sentence may be partial). Every cut step goes to the
    observer as a "truncated" record."""
    if on_truncation not in TRUNCATION_POLICIES:
        raise ValueError(f"no truncation policy {on_truncation!r}; the policies are {', '.join(TRUNCATION_POLICIES)}")
    notify = observer or (lambda event: None)
    message = engine.case.message(message_id) if message_id is not None else None
    arrival = given = None
    if answer is not None:
        given = next((e for e in engine.journal.events() if e.seq == answer), None)
        if given is None or given.kind not in ANSWERS:
            raise ValueError(f"event {answer} is no answer: a turn opens on {', '.join(ANSWERS)}")
        speaker = given.data["member"]
    elif document is not None:
        brought = engine.case.document(document)
        assert brought is not None  # the runner opens a turn only on a document the case holds
        latest = brought.latest
        arrival, speaker = (document, latest.version, latest.by), latest.by
    elif message is None:
        raise KeyError(message_id)
    else:
        speaker = message.member
    tail: list[Turn] = []
    result = TurnResult("", 0, False, "cap")
    while result.steps < cap:
        request = envelope.request(
            engine.case, speaker=speaker, message=message, now=engine.clock.now(), arrival=arrival, answer=given
        )
        request = type(request)(request.system, request.tools, request.messages + tuple(tail))
        reply = model.step(request)
        result.steps += 1
        notify({"kind": "model_call", "step": result.steps, "request": request, "reply": reply})
        cut = reply.stop == CUT
        if cut:
            result.truncated += 1
            notify(
                {
                    "kind": "truncated",
                    "step": result.steps,
                    "stop": reply.stop,
                    "text": reply.text,
                    "calls": len(reply.calls),
                    "reasoning": dict(reply.reasoning),
                }
            )
        if reply.text.strip():
            result.reply, result.cut_reply = reply.text, cut
        if reply.calls:
            results = []
            for call in reply.calls:
                outcome = engine.act(call.name, call.arguments)
                result.outcomes.append(outcome)
                if not outcome.ok:
                    notify(
                        {
                            "kind": "refusal",
                            "action": call.name,
                            "arguments": call.arguments,
                            "reasons": outcome.reasons,
                        }
                    )
                results.append(ToolResult(call.id, outcome.ok, _content(outcome)))
            tail += [
                Turn("assistant", reply.text, reply.calls, carried=reply.carried),
                Turn("user", results=tuple(results)),
            ]
            if result.e6:
                result.ended = "e6"
                break
            continue
        if cut:  # the one policy, "end": the turn ends here, with the truncation recorded
            result.ended = "truncated"
            break
        pending = _owned_open_questions(engine, message) if message is not None else []
        if pending and not result.e6:
            result.e6 = True
            tail += [
                Turn("assistant", reply.text, carried=reply.carried),
                Turn(
                    "user",
                    "Turn-end check (E6): the speaker's message came after questions they own that "
                    f"are still open: {', '.join(pending)}. Record the answer, or say what is missing.",
                ),
            ]
            continue
        result.ended = "e6" if result.e6 else "reply"
        break
    posted = engine.reply(result.reply)  # the agent's reply is journaled, a message (none if blank)
    notify(
        {
            "kind": "reply",
            "text": result.reply,
            "steps": result.steps,
            "ended": result.ended,
            "truncated": result.cut_reply,
            "message": posted.value if posted.ok else None,
        }
    )
    return result


def _owned_open_questions(engine: Engine, message) -> list[str]:
    """E6: questions raised before the message, owned by a role the speaker was bound to when writing, not closed."""
    case = engine.case
    return [
        q.id
        for q in case.questions
        if q.state != "closed" and q.seq < message.seq and case.is_bound(message.member, q.owner, at=message.seq)
    ]


def _content(outcome: Outcome) -> str:
    if not outcome.ok:
        return "refused: " + "; ".join(outcome.reasons)
    return "ok" if outcome.value is None else "ok: " + json.dumps(outcome.value, ensure_ascii=False)


# --------------------------------------------------------------------------- the reference's own engine


class Lines:
    """A journal's lines in memory: the reference engine's own store."""

    def __init__(self, lines: list[bytes]):
        self._lines = list(lines)

    def append(self, line: bytes) -> None:
        self._lines.append(line)

    def lines(self):
        return iter(list(self._lines))


def lines_of(engine: Engine) -> list[bytes]:
    return list(engine.journal._store.lines())


def clock_of(clock: Any) -> Any:
    """The clock's own copy: a recorder's inner clock (its readings to come), never the recorder (it would write)."""
    inner = getattr(clock, "clock", None)
    return copy.deepcopy(inner if inner is not None and hasattr(clock, "sidecar") else clock)


def fork(engine: Engine) -> Engine:
    """An engine of its own on the same journal: its own store, its own clock (the same readings to come), its own
    copies of the targets, and the case and events exactly as the engine holds them in memory (an engine that applied
    its events in process keeps their data in the order it was written; one folded from the stored lines has the
    canonical order), so the reference reads what the new path reads, and changes nothing it reads."""
    twin = Engine(Lines(lines_of(engine)), clock_of(engine.clock), targets=copy.deepcopy(engine.targets))
    twin.case = copy.deepcopy(engine.case)
    twin.journal._events = copy.deepcopy(engine.journal._events)
    return twin


# --------------------------------------------------------------------------- the lockstep


class Lockstep:
    """Each agent turn twice, the reference first on a fork, then the new path; each step's request and the journal
    compared. `reference(model)` gives the reference's model for a turn (None: the turn is excluded, with a reason)."""

    def __init__(
        self, new: Callable[..., Any], reference: Callable[[Any], tuple[Any, str | None]], carried: str = "same"
    ):
        """`carried="count"` compares each turn's carried blocks by their number alone: on a chat model's path they
        are the provider's opaque blocks in LangChain's form, and their content is checked on the wire instead (the
        semantic diff)."""
        self.new, self.reference, self.carried = new, reference, carried
        self.turns = self.steps = 0
        self.failures: list[str] = []
        self.excluded: Counter[str] = Counter()
        self.where = "-"

    def run_turn(self, engine: Engine, model: Any, message_id: str | None = None, **options: Any) -> Any:
        twin_model, why = self.reference(model)
        if twin_model is None:
            self.excluded[f"{self.where}: {why}"] += 1
            return self.new(engine, model, message_id, **options)
        head = engine.journal.head
        try:
            twin = fork(engine)
        except Exception as error:  # a target that can't be copied
            self.excluded[f"{self.where}: no fork ({type(error).__name__})"] += 1
            return self.new(engine, model, message_id, **options)
        expected: list[Any] = []
        got: list[Any] = []
        outer = options.get("observer")

        def mine(event: dict) -> None:
            if event["kind"] == "model_call":
                got.append(event["request"])
            if outer is not None:
                outer(event)

        theirs = {k: v for k, v in options.items() if k != "observer"}
        try:
            reference_error = None
            run_turn(twin, twin_model, message_id, observer=_requests(expected), **theirs)
        except Exception as error:
            reference_error = error
        try:
            result = self.new(engine, model, message_id, **{**options, "observer": mine})
        except Exception as error:
            if reference_error is None or type(reference_error) is not type(error):
                self.failures.append(f"{self.where}: the new path raised {error!r}, the reference {reference_error!r}")
            raise
        self.turns += 1
        self.steps += len(got)
        if reference_error is not None:
            self.failures.append(f"{self.where}: the reference raised {reference_error!r}, the new path did not")
        elif _shown(got, self.carried) != _shown(expected, self.carried):
            first = next((i for i, (a, b) in enumerate(zip(got, expected)) if a != b), min(len(got), len(expected)))
            self.failures.append(f"{self.where}: step {first + 1}'s request differs ({len(got)} vs {len(expected)})")
        elif lines_of(engine)[head:] != lines_of(twin)[head:]:
            self.failures.append(f"{self.where}: the journal differs after the turn")
        return result

    def summary(self) -> dict:
        return {
            "turns": self.turns,
            "steps": self.steps,
            "failures": self.failures,
            "excluded": dict(sorted(self.excluded.items())),
        }


def _shown(requests: list[Any], carried: str) -> list[Any]:
    if carried == "same":
        return requests
    import dataclasses

    def turn(t: Any) -> Any:
        return dataclasses.replace(t, carried=("block",) * len(t.carried))

    return [dataclasses.replace(r, messages=tuple(turn(t) for t in r.messages)) for r in requests]


def _requests(into: list) -> Callable[[dict], None]:
    def observe(event: dict) -> None:
        if event["kind"] == "model_call":
            into.append(event["request"])

    return observe


def scripted_reference(model: Any) -> tuple[Any, str | None]:
    """A pure-list Scripted port's own copy (its script to come), for the reference; anything else excluded."""
    from workflow_kernel.adapters.scripted import Scripted

    if type(model) is not Scripted:
        return None, f"model {type(model).__name__}"
    if Engine.act is not _ACT:
        return None, "Engine.act patched"
    return copy.deepcopy(model), None


#: The engine's act as each test's body starts (after its autouse fixtures: the clause suite's own reason check, which
#: only asserts, wraps it for every test): a turn run once the test itself has patched it is excluded.
_ACT = Engine.act


# --------------------------------------------------------------------------- the pytest plugin

_lockstep: Lockstep | None = None


def pytest_configure(config: Any) -> None:
    global _lockstep
    import workflow_kernel.kernel.turns as turns

    _lockstep = Lockstep(turns.run_turn, scripted_reference)
    turns.run_turn = _lockstep.run_turn  # type: ignore[assignment]
    if "workflow_kernel.host.acts" in sys.modules:
        sys.modules["workflow_kernel.host.acts"].run_turn = _lockstep.run_turn


def pytest_collection_finish(session: Any) -> None:
    import workflow_kernel.host.acts as acts  # imported by now through the tests, or here

    assert _lockstep is not None
    acts.run_turn = _lockstep.run_turn  # type: ignore[assignment]


def pytest_runtest_setup(item: Any) -> None:
    assert _lockstep is not None
    _lockstep.where = item.nodeid


def _test_starts() -> None:
    global _ACT
    _ACT = Engine.act


try:
    import pytest as _pytest

    @_pytest.hookimpl(tryfirst=True)
    def pytest_runtest_call(item: Any) -> None:
        _test_starts()

except ImportError:  # the semantic diff alone needs no pytest
    pass


def pytest_sessionfinish(session: Any, exitstatus: int) -> None:
    assert _lockstep is not None
    out = Path(session.config.getoption("--lockstep-out", default=None) or "")
    summary = _lockstep.summary()
    if out.name:
        out.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    if summary["failures"]:
        session.exitstatus = 1


def pytest_addoption(parser: Any) -> None:
    parser.addoption("--lockstep-out", default=None, help="where the lockstep's JSON summary goes")


# --------------------------------------------------------------------------- the semantic diff

#: Section 6's differences, listed in advance: the caching middleware's two points, after the tools and on the last
#: message (item 6); a blank assistant text sent as "." where today sends "(no text)", an unsigned or `{}` reasoning
#: block not carried back, and a signed block that streamed no text sent back with `text: ""` (Converse's own shape,
#: text being required) where today's streamed adapter left `text` out, a combination today never ran live (item 8).
LISTED = (
    "cache point after the tools",
    "cache point on the last message",
    "blank text",
    "reasoning block dropped",
    "empty reasoning text",
)
POINT = {"cachePoint": {"type": "default"}}


def _canonical(value: Any) -> str:
    def encode(o: Any) -> Any:
        if isinstance(o, (bytes, bytearray)):
            return {"__bytes__": bytes(o).hex()}
        raise TypeError(type(o).__name__)

    return json.dumps(value, sort_keys=True, ensure_ascii=False, default=encode)


def semantic_diff(sent: dict, expected: dict) -> tuple[Counter, list[str]]:
    """The listed differences found (counted), and every other difference, between the Converse request the new path
    sent and today's `to_converse` of the same kernel request."""
    sent, listed = copy.deepcopy(sent), Counter()
    tools = sent.get("toolConfig", {}).get("tools", [])
    if tools and tools[-1] == POINT:
        tools.pop()
        listed["cache point after the tools"] += 1
    messages = sent.get("messages", [])
    if messages and messages[-1]["content"] and messages[-1]["content"][-1] == POINT:
        messages[-1]["content"].pop()
        listed["cache point on the last message"] += 1
    for got, want in zip(messages, expected.get("messages", [])):
        if (
            got.get("role") == "assistant"
            and got["content"] == [{"text": "."}]
            and want["content"] == [{"text": "(no text)"}]
        ):
            got["content"] = want["content"]
            listed["blank text"] += 1
        if _without_empty_text(got["content"]) == want["content"] and got["content"] != want["content"]:
            got["content"] = want["content"]
            listed["empty reasoning text"] += 1
        dropped = [b for b in want["content"] if "reasoningContent" in b and _unsigned(b) and b not in got["content"]]
        if dropped and [b for b in want["content"] if b not in dropped] == got["content"]:
            got["content"] = list(want["content"])
            listed["reasoning block dropped"] += len(dropped)
    others = []
    for key in sorted(set(sent) | set(expected)):
        if _canonical(sent.get(key)) != _canonical(expected.get(key)):
            others.append(key)
    return listed, others


def _without_empty_text(content: list) -> list:
    """The content with each reasoning block's empty `text` left out (as today's streamed adapter builds a block that
    streamed no text)."""
    out = []
    for block in content:
        text = block.get("reasoningContent", {}).get("reasoningText")
        if isinstance(text, dict) and text.get("text") == "":
            block = {"reasoningContent": {"reasoningText": {k: v for k, v in text.items() if k != "text"}}}
        out.append(block)
    return out


def _unsigned(block: dict) -> bool:
    content = block["reasoningContent"]
    return "redactedContent" not in content and not content.get("reasoningText", {}).get("signature")


def expected_converse(request: Any, model_id: str, max_tokens: int, additional: dict | None) -> dict:
    """Today's Converse arguments for a kernel request (adapters.bedrock.to_converse), as BedrockModel sends them."""
    from workflow_kernel.adapters.bedrock import to_converse

    out = to_converse(request, model_id, max_tokens=max_tokens, cache=True)
    if additional:
        out["additionalModelRequestFields"] = additional
    return out


# --------------------------------------------------------------------------- the command line


def reference_source() -> str:
    """The reference loop's text, normalised: run_turn, _owned_open_questions and _content as embedded here, each line's
    trailing whitespace stripped, the three joined by one blank line."""
    blocks = [inspect.getsource(f) for f in (run_turn, _owned_open_questions, _content)]
    return "\n\n".join("\n".join(line.rstrip() for line in block.strip("\n").splitlines()) for block in blocks) + "\n"


def verbatim() -> dict:
    """The reference loop against its pin: the SHA-256 of its normalised text is REFERENCE_SHA256. No git history is
    needed."""
    digest = hashlib.sha256(reference_source().encode("utf-8")).hexdigest()
    return {"verbatim": digest == REFERENCE_SHA256, "sha256": digest}


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    command = argv.pop(0) if argv else "lockstep"
    if command == "verbatim":
        found = verbatim()
        print(json.dumps(found))
        return 0 if found["verbatim"] else 1
    if command != "lockstep":
        print(__doc__)
        return 2
    import pytest

    out = ROOT / ".lockstep.json"
    sys.path.insert(0, str(Path(__file__).parent))
    options = ["-p", "request_parity", "-q", "-p", "no:cacheprovider", f"--lockstep-out={out}"]
    code = pytest.main(options + (argv or ["tests/clauses"]))
    print(out.read_text(encoding="utf-8"))
    out.unlink()
    return int(code)


if __name__ == "__main__":
    sys.exit(main())
