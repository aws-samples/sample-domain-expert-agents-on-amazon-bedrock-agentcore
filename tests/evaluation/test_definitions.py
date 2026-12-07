"""The judge's label definitions: the core (eval/judge/definitions.yaml), the framework's own and quoted verbatim in
the framework, and the texts the judge is shown with each task's question, a pack's guidance."""

import hashlib
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from workflow_kernel.adapters.scripted import Scripted, say  # noqa: E402
from workflow_kernel.evaluation import requests as asks  # noqa: E402
from workflow_kernel.evaluation.judge import CORE_PATH, Judge, load_definitions, load_instrument  # noqa: E402

FRAMEWORK = Path(__file__).resolve().parents[2] / "docs" / "evaluation" / "framework.md"

#: The core: eval/judge/definitions.yaml exactly as committed in 27f1a4f, world-neutral.
CORE_SHA256 = "a194c3b3134cfd5735133abf2a5d5dc95145de9a8c8de803872718788909e58e"
#: The texts the judge is shown, one per task: the core and the dev pack's guidance, assembled (judge.assemble).
SHOWN = load_instrument()[0]


def test_the_core_is_the_world_neutral_file_of_27f1a4f():
    raw = CORE_PATH.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == CORE_SHA256
    core, sha = load_definitions(CORE_PATH)
    assert set(core) == {"status", "sentence", "simulator", "support"} and sha == CORE_SHA256


def test_the_framework_quotes_each_core_text_verbatim():
    flat = re.sub(r"\s+", " ", FRAMEWORK.read_text(encoding="utf-8"))
    for key, text in load_definitions(CORE_PATH)[0].items():
        assert f'> "{text}"' in flat, key


def test_the_support_judge_is_shown_the_support_definition_between_the_view_and_its_question():
    judge = Judge(Scripted([say('{"verdict": "supported"}')]))
    assert judge.support("x is i\n[doc o] i is the one.") == "supported"
    shown = judge.model.requests[0].messages[-1].text
    assert shown == (
        f"x is i\n[doc o] i is the one.\n\n{SHOWN['support']}\n\nDoes the evidence, with the reasons "
        "if given, support the claim on the first line?"
    )
    assert asks.support("v", {"support": "DEF"}).user == (
        "v\n\nDEF\n\nDoes the evidence, with the reasons if given, support the claim on the first line?"
    )


def test_the_status_question_asks_whether_the_sentence_reports_the_record():
    assert asks.status("v", {"status": "DEF"}).user == (
        "v\n\nDEF\n\nDoes the sentence report the state of the case's record?"
    )


def test_a_runs_and_a_captures_support_requests_carry_the_support_definition(tmp_path):
    sys.path.insert(0, str(Path(__file__).parent.parent / "clauses"))
    from helpers import engine_with_case

    from workflow_kernel.evaluation import metrics
    from workflow_kernel.evaluation.records import Sidecar
    from workflow_kernel.evaluation.scoring import Timeline

    engine = engine_with_case()
    engine.act("focus", {"stage": "m.a"})
    q = engine.post("u1", "x is i").value
    engine.act(
        "establish",
        {"expectation": "m.a.x", "state": "established", "value": ["i"], "reasons": "…", "evidence": [{"message": q}]},
    )
    timeline = Timeline(engine.journal.events())
    built = asks.claim_requests(timeline, definitions={"support": "DEF"})
    (request,) = [r for _, r in built if r.question == "support"]
    assert "\n\nDEF\n\n" in request.user
    own = dict(SHOWN, support="DEF-SUPPORT")
    judge = Judge(Scripted([say('{"verdict": "supported"}')] * 10), definitions=own)
    metrics.run_metrics(timeline, Sidecar(), {"traps": []}, judge, [])
    assert "\n\nDEF-SUPPORT\n\n" in judge.model.requests[0].messages[-1].text  # the run path: the judge's definitions
    from test_capture import captured

    _, result = captured(tmp_path)
    supports = [r for r in result["requests"] if r["question"] == "support"]
    assert supports and all(f"\n\n{SHOWN['support']}\n\n" in r["request"]["user"] for r in supports)
