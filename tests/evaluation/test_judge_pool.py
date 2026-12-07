"""Concurrent judge calls (evaluation.judge.fan), in calibration and in scoring; the runs stay sequential. With k=1
the calls run one by one, in today's order; with k=6 the results are the same. Every judge.jsonl line is whole,
every tally exact, and no reply sentence is judged before its own status verdict exists. The judge is faked."""

import json
import random
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "clauses"))
sys.path.insert(0, str(Path(__file__).parent))

from placeholder_pack import index_over  # noqa: E402
from registers import DEFINITIONS, items_file, register  # noqa: E402
from test_sentence_task import SUPPORT, replies_case, sentence_item, status_item  # noqa: E402

from workflow_kernel.adapters.scripted import Scripted, say  # noqa: E402
from workflow_kernel.evaluation import metrics  # noqa: E402
from workflow_kernel.evaluation import requests as asks  # noqa: E402
from workflow_kernel.evaluation.judge import Judge, fan  # noqa: E402
from workflow_kernel.evaluation.records import Sidecar  # noqa: E402
from workflow_kernel.evaluation.scoring import Timeline  # noqa: E402
from workflow_kernel.kernel.conversation import ModelReply  # noqa: E402


class Fake:
    """A thread-safe fake judge model: each reply a function of the request alone, after a random short sleep, so
    concurrent calls finish out of order. It keeps every request and the order the replies were given in."""

    def __init__(self, answer, sleep=0.004):
        self.answer, self.sleep, self.lock = answer, sleep, threading.Lock()
        self.requests, self.replied = [], []

    def step(self, request):
        with self.lock:
            self.requests.append(request)
        if self.sleep:
            time.sleep(random.random() * self.sleep)
        reply = self.answer(request)
        with self.lock:
            self.replied.append(request)
        return reply

    def parameters(self):
        return {"model": "fake"}


def answer(request):
    """The sentence-task batch's judge: status by whether the sentence asks, everything else its first verdict."""
    allowed = request.system[1].removeprefix("Allowed verdicts: ").split(", ")
    if "states" in allowed:
        sentence = next(line for line in request.messages[-1].text.splitlines() if line.startswith("Sentence: "))
        return say(f'{{"verdict": "{"does_not_state" if sentence.rstrip().endswith("?") else "states"}"}}')
    return say(f'{{"verdict": "{allowed[0]}"}}')


def scored_batch(tmp_path, workers):
    from helpers import dump
    from test_runner import agent, write_pack

    from workflow_kernel.evaluation.batch import run_batch

    root, methods = write_pack(tmp_path)
    sealed = tmp_path / "register.yaml"
    sealed.write_text(dump(register()))
    items = items_file(
        tmp_path / "items.jsonl", [SUPPORT, sentence_item(), status_item(), status_item("Is d p?", "does_not_state")]
    )
    judge = Judge(Fake(answer, sleep=0.002 if workers > 1 else 0))
    models = {"agent": {"model": "scripted"}, "simulator": {"model": "scripted"}, "judge": {"model": "fake"}}
    summary = run_batch(
        root,
        methods,
        tmp_path / "out",
        n=2,
        agent=lambda: Scripted(agent()),
        simulator=lambda: Scripted([say("PASS")] * 50),
        models=models,
        register=sealed,
        judge=judge,
        calibration_items=items,
        judge_workers=workers,
    )
    lines = (tmp_path / "out" / "judge.jsonl").read_text().splitlines()
    return summary, judge, lines


def content(summary):
    """What a batch decides, without its timings and paths."""
    keep = ("calibration", "traps", "values", "simulator", "acceptance", "dropped", "engine_faults", "coverage")
    runs = [
        {k: r[k] for k in ("run", "gates", "simulator", "ended", "turns", "delivered") if k in r}
        for r in summary["runs"]
    ]
    return {
        **{k: summary.get(k) for k in keep},
        "runs": runs,
        "judge": {k: v for k, v in summary["judge"].items() if k != "model"},
    }


def test_six_workers_give_the_same_verdicts_scores_calibration_and_gates_as_one(tmp_path, ungated):
    one, serial, serial_lines = scored_batch(tmp_path / "one", 1)
    six, parallel, parallel_lines = scored_batch(tmp_path / "six", 6)
    assert content(one) == content(six)  # calibration records, trap and value scores, gates, sentence selection
    assert one["values"]["metrics"]["replies"]["selected"] > 0  # a sentence task with status selection

    def unordered(lines):
        return sorted(
            json.dumps({k: v for k, v in json.loads(line).items() if k != "cost"}, sort_keys=True) for line in lines
        )

    assert unordered(serial_lines) == unordered(parallel_lines)  # the same records, in whatever order
    assert len(serial.model.requests) == len(parallel.model.requests)
    manifests = [
        json.loads((tmp_path / d / "out" / "manifest.json").read_text())["extra"]["judge_workers"]
        for d in ("one", "six")
    ]
    assert manifests == [1, 6]


def test_one_worker_calls_in_todays_order():
    judge = Judge(Fake(lambda r: say('{"verdict": "supported"}'), sleep=0))
    built = [asks.support(f"x is {n}\n[doc o] {n}.", DEFINITIONS) for n in range(20)]
    assert fan(judge, judge.ask, built) == ["supported"] * 20
    assert [r.messages[-1].text for r in judge.model.requests] == [b.user for b in built]  # one by one, in order


def test_every_judge_jsonl_line_is_whole_under_concurrency(tmp_path):
    big = "x" * 200_000
    judge = Judge(Fake(lambda r: say(f'{big} {{"verdict": "supported"}}'), sleep=0.01), workers=6)
    sidecar = Sidecar(tmp_path / "judge.jsonl")
    judge.record = sidecar.add
    built = [asks.support(f"x is {n}\n[doc o] {n}.", DEFINITIONS).keyed(1, n, 0) for n in range(60)]
    assert fan(judge, judge.ask, built) == ["supported"] * 60
    lines = (tmp_path / "judge.jsonl").read_text().splitlines()
    records = [json.loads(line) for line in lines]  # every line valid JSON: none interleaved
    assert len(records) == 60 and sorted(r["key"][1] for r in records) == list(range(60))
    assert all(r["reply"].startswith(big) for r in records)


def test_the_tallies_are_exact_under_concurrency():
    def reply(request):
        n = int(request.messages[-1].text.split("x is ")[1].split("\n")[0])
        if n % 5 == 0:
            return ModelReply(stop="content_filtered")
        if n % 5 == 1:
            return say("no verdict here")
        return say('{"verdict": "supported"}')

    judge = Judge(Fake(reply, sleep=0.005), workers=6)
    built = [asks.support(f"x is {n}\n[doc o] {n}.", DEFINITIONS).keyed(1, n, 0) for n in range(100)]
    verdicts = fan(judge, judge.ask, built)
    assert verdicts.count(None) == 40 and verdicts.count("supported") == 60
    assert (len(judge.filtered), len(judge.errors)) == (20, 20)  # each filtered once; each parse error after a retry
    assert judge.counts() == {
        "parse_errors": {"calibration": {}, "run": {"support": 20}},
        "filtered": {"calibration": {}, "run": {"support": 20}},
    }
    assert len(judge.model.requests) == 20 + 2 * 20 + 60  # a filtered reply is never retried; a parse error once


def test_no_sentence_is_judged_before_its_own_status_verdict():
    engine, sidecar = replies_case()
    statuses: dict[str, float] = {}
    lock = threading.Lock()

    def reply(request):
        key = request.messages[-1].text.split("Sentence: ")[-1].split("\n")[0]
        allowed = request.system[1]
        if "states" in allowed:
            time.sleep(random.random() * 0.01)
            with lock:
                statuses[key] = time.monotonic()
            return say('{"verdict": "states"}')
        with lock:
            assert key in statuses, key  # its status verdict exists already
        return say('{"verdict": "supported"}')

    status_judge = Judge(Fake(reply, sleep=0.005), workers=6)
    result = metrics._replies(Timeline(engine.journal.events()), sidecar, status_judge, status_judge)
    assert result["selected"] == result["candidates"] > 1 and sum(result["sentences"].values()) == result["selected"]


def test_the_batch_sets_the_judges_workers_and_the_commands_default_to_six(tmp_path, monkeypatch, ungated):
    _, parallel, _ = scored_batch(tmp_path, 6)
    assert parallel.workers == 6
    from workflow_kernel.evaluation.__main__ import JUDGE_WORKERS, build_parser

    assert JUDGE_WORKERS == 6
    for command in (
        [
            "batch",
            "--pack",
            str(index_over(tmp_path / "index")),
            "--set",
            "p",
            "--out",
            "o",
            "--agent-model",
            "a",
            "--simulator-model",
            "s",
        ],
        ["calibrate", "--pack", "p", "--items", "i"],
        [
            "regate",
            "--pack",
            str(index_over(tmp_path / "index")),
            "--set",
            "p",
            "--register",
            "r",
            "--items",
            "i",
            "--batch",
            "b",
            "--out",
            "o",
        ],
    ):
        args = build_parser().parse_args(command + ["--profile", "x", "--region", "r"])
        assert args.judge_workers == 6, command
    import workflow_kernel.adapters.bedrock as bedrock
    import workflow_kernel.evaluation.batch as batches
    from workflow_kernel.evaluation.__main__ import main

    class Model(Scripted):
        def parameters(self):
            return {"model": "m"}

    monkeypatch.setattr(bedrock.BedrockModel, "from_profile", classmethod(lambda cls, *a, **k: Model([])))
    seen = {}
    monkeypatch.setattr(batches, "run_batch", lambda *a, **k: seen.update(k) or {"runs": []})
    assert (
        main(
            [
                "batch",
                "--pack",
                str(index_over(tmp_path / "index")),
                "--set",
                "p",
                "--out",
                "o",
                "--agent-model",
                "a",
                "--simulator-model",
                "s",
                "--profile",
                "x",
                "--region",
                "r",
                "--judge-workers",
                "3",
            ]
        )
        == 0
    )
    assert seen["judge_workers"] == 3 and seen["judge"].workers == 3


def test_compare_reads_each_requests_last_attempt_whatever_the_line_order():
    from workflow_kernel.evaluation import sample as sampler

    keys = [{"id": "a", "task": "support", "key": ["b", 1, 5, 0], "round": 1, "order": 0, "definition_sha256": "x"}]
    gates = {task: dict.fromkeys(labels, "not assessable") for task, labels in asks.ALLOWED.items()}
    first = {"kind": "judgement", "question": "support", "key": [1, 5, 0], "verdict": None, "attempt": 1}
    second = dict(first, verdict="supported", attempt=2)
    for judged in ([first, second], [second, first]):
        result = sampler.compare(judged, keys, {"a": "supported"}, gates)["support"]
        assert (result["n"], result["agreement"]) == (1, 1.0), judged


def test_the_judge_models_own_retries_are_logged_beside_the_judgements(tmp_path):
    from workflow_kernel.evaluation.batch import judge_record, log_retries

    class Throttled(Fake):
        observer = None

        def step(self, request):
            self.observer({"event": "retry", "code": "ThrottlingException", "message": "slow down", "attempt": 1})
            return super().step(request)

    judge = Judge(Throttled(lambda r: say('{"verdict": "supported"}'), sleep=0.002), workers=6)
    judged = Sidecar(tmp_path / "judge.jsonl")
    judge.record = judge_record(judged, "judge", "fake", None)
    log_retries(judge, judged)
    built = [asks.support(f"x is {n}\n[doc o] {n}.", DEFINITIONS).keyed(1, n, 0) for n in range(12)]
    assert fan(judge, judge.ask, built) == ["supported"] * 12
    entries = Sidecar.load(tmp_path / "judge.jsonl").entries
    assert [e["kind"] for e in entries].count("infrastructure") == 12 == len(judged.of("judgement"))
    assert all(e["role"] == "judge" and e["code"] == "ThrottlingException" for e in judged.of("infrastructure"))
