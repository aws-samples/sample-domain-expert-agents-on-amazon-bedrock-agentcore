"""A transient, non-throttling provider error in a judge call: the judge's model retries a connection-level failure
with the throttle's bounded backoff, each attempt logged; one it does not clear leaves the call unjudged, fail-closed,
counted, never raised, so a batch never ends on it. The agent's and the simulators' models are unchanged."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "clauses"))
sys.path.insert(0, str(Path(__file__).parent))

from registers import DEFINITIONS, items_file, register  # noqa: E402
from test_bedrock_adapter import SlowClient, request  # noqa: E402
from test_judge_pool import Fake  # noqa: E402
from test_sentence_task import SUPPORT, sentence_item, status_item  # noqa: E402

from workflow_kernel.adapters.bedrock import ATTEMPTS, BedrockModel, ProviderError  # noqa: E402
from workflow_kernel.adapters.scripted import Scripted, say  # noqa: E402
from workflow_kernel.evaluation import requests as asks  # noqa: E402
from workflow_kernel.evaluation.judge import Judge, fan  # noqa: E402


class SSLError(Exception):
    """As botocore raises it: "SSL validation failed … UNEXPECTED_EOF_WHILE_READING"."""


class ConnectionClosedError(Exception):
    pass


class ReadTimeoutError(Exception):
    pass


def ssl():
    return SSLError(
        "SSL validation failed for https://runtime: EOF occurred in violation of protocol "
        "(_ssl.c:1006) UNEXPECTED_EOF_WHILE_READING"
    )


def test_the_judges_model_retries_a_connection_failure_with_backoff_and_logs_each_attempt():
    events, slept = [], []
    client = SlowClient([ssl(), ConnectionClosedError("Connection was closed before we received a valid response")])
    model = BedrockModel(client, "eu.judge", observer=events.append, sleep=slept.append, retry_connections=True)
    assert model.step(request()).text == "ok"  # cleared on the third attempt
    assert len(client.requests) == 3 and slept == [1, 2]  # the throttle's backoff
    slept.clear()
    assert [(e["event"], e["code"]) for e in events] == [("retry", "SSLError"), ("retry", "ConnectionClosedError")]

    class Reset(ConnectionClosedError):  # a subclass the list does not name: classified by its class's ancestry
        pass

    reset = SlowClient([Reset("connection reset by peer")])
    assert BedrockModel(reset, "eu.judge", sleep=slept.append, retry_connections=True).step(request()).text == "ok"
    events.clear()
    stubborn = SlowClient([ssl() for _ in range(ATTEMPTS)])
    with pytest.raises(ProviderError):
        BedrockModel(stubborn, "eu.judge", observer=events.append, sleep=slept.append, retry_connections=True).step(
            request()
        )
    assert len(stubborn.requests) == ATTEMPTS and events[-1]["event"] == "failure"  # bounded


def test_no_other_model_retries_a_connection_failure_and_no_model_retries_a_read_timeout():
    events, slept = [], []
    client = SlowClient([ssl()])
    with pytest.raises(ProviderError):
        BedrockModel(client, "eu.agent", observer=events.append, sleep=slept.append).step(request())
    assert len(client.requests) == 1 and slept == []  # the agent's and the simulators': unchanged
    timeout = SlowClient([ReadTimeoutError("Read timeout on endpoint URL")])
    with pytest.raises(ProviderError):
        BedrockModel(timeout, "eu.judge", sleep=slept.append, retry_connections=True).step(request())
    assert len(timeout.requests) == 1 and slept == []  # a retried long call is billed again: never retried


class Failing:
    """A judge model whose calls on some requests raise a provider error its retries did not clear."""

    def __init__(self, answer, fails):
        self.inner, self.fails, self.requests = Fake(answer, sleep=0), fails, []

    def step(self, request):
        self.requests.append(request)
        if self.fails(request):
            raise ProviderError("SSLError", "UNEXPECTED_EOF_WHILE_READING")
        return self.inner.step(request)


def test_a_provider_error_in_a_judge_call_is_unjudged_counted_and_never_raised():
    judge = Judge(
        Failing(lambda r: say('{"verdict": "supported"}'), lambda r: "x is 3" in r.messages[-1].text), workers=6
    )
    built = [asks.support(f"x is {n}\n[doc o] {n}.", DEFINITIONS).keyed(1, n, 0) for n in range(6)]
    assert fan(judge, judge.ask, built) == ["supported"] * 3 + [None] + ["supported"] * 2
    (error,) = judge.errors
    assert error["question"] == "support" and "UNEXPECTED_EOF_WHILE_READING" in error["provider_error"]
    assert judge.counts()["parse_errors"]["run"] == {"support": 1}  # counted as a judge error, per phase


def test_a_batch_whose_judge_hits_provider_errors_completes_and_applies_r6(tmp_path, ungated):
    from helpers import dump
    from test_runner import agent
    from test_simulator_gate import simulated_pack, simulator_item, speaking

    from workflow_kernel.evaluation.batch import run_batch

    def answer(request):
        allowed = request.system[1].removeprefix("Allowed verdicts: ").split(", ")
        if "states" in allowed:
            sentence = next(line for line in request.messages[-1].text.splitlines() if line.startswith("Sentence: "))
            return say(f'{{"verdict": "{"does_not_state" if sentence.rstrip().endswith("?") else "states"}"}}')
        return say(f'{{"verdict": "{"within_brief" if "within_brief" in allowed else allowed[0]}"}}')

    def fails(request):  # every run-time status and simulator call (not calibration's)
        allowed = request.system[1]
        text = request.messages[-1].text
        replayed = any(item["request"]["user"] == text for item in items)
        return not replayed and ("states" in allowed or "within_brief" in allowed)

    items = [
        SUPPORT,
        sentence_item(),
        status_item(),
        status_item("Is d p?", "does_not_state"),
        simulator_item("The answer for d is p.", "within_brief"),
    ]
    root, methods = simulated_pack(tmp_path)
    sealed = tmp_path / "register.yaml"
    sealed.write_text(dump(register()))
    judge = Judge(Failing(answer, fails))
    summary = run_batch(
        root,
        methods,
        tmp_path / "out",
        n=1,
        agent=lambda: Scripted(agent()),
        simulator=speaking,
        models={"agent": {"model": "a"}, "simulator": {"model": "s"}, "judge": {"model": "j"}},
        register=sealed,
        judge=judge,
        calibration_items=items_file(tmp_path / "items.jsonl", items),
    )
    assert (tmp_path / "out" / "report.json").exists()  # the batch ended, with its report
    run = summary["runs"][0]
    assert run["simulator"]["status"] == "checked" and run["simulator"]["breaches"]
    assert all(b["unjudged"] for b in run["simulator"]["breaches"])  # each unjudged message counts as a breach
    replies = summary["values"]["metrics"]["replies"]
    assert replies["selected"] == replies["candidates"] > 0  # each unjudged status sentence selected
    assert summary["judge"]["counts"]["parse_errors"]["run"]["status"] == replies["candidates"]
    report = json.loads((tmp_path / "out" / "report.json").read_text())
    assert report["judge"]["parse_errors"] == len(judge.errors)
