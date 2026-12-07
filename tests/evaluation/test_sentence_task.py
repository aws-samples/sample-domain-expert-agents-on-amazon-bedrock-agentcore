"""Sentence faithfulness, judged with four verdicts against the record as of the judged
sentence's journal position; calibration per task (support, sentence, status), each with its own three passes
and gates, on frozen captured requests; deliverable and reply sentence metrics usable only when the sentence task
passed, "uncalibrated" until sentence items exist; reply sentences selected by the status judge (option (a)), with no
reply verdicts until the status task passed; the reply metric skips the last sentence of a cut reply, and counts the
skips."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "clauses"))
sys.path.insert(0, str(Path(__file__).parent))

from helpers import engine_with_case  # noqa: E402
from registers import DEFINITIONS, items_file, register, replay, view_of  # noqa: E402
from test_definitions import SHOWN  # noqa: E402

from workflow_kernel.adapters.scripted import Scripted, say  # noqa: E402
from workflow_kernel.evaluation import evidence, metrics, report  # noqa: E402
from workflow_kernel.evaluation import requests as asks  # noqa: E402
from workflow_kernel.evaluation.judge import Judge  # noqa: E402
from workflow_kernel.evaluation.records import Sidecar  # noqa: E402
from workflow_kernel.evaluation.scoring import Timeline  # noqa: E402

SUPPORT = replay(asks.support("x is i\n[doc o] i is the one.", DEFINITIONS), "supported", "c1")


def sentence_item(sentence="x is i.", expected="supported", id=None):
    record = "m.a.x (…): i (judgement, established; stale: no; stage confirmed: no)"
    return replay(asks.sentence(sentence, record, None, DEFINITIONS), expected, id or f"s-{expected}")


def status_item(sentence="I recorded x as i.", expected="states", reply="I recorded x as i. Is d p?", id=None):
    view = evidence.status_view(reply, sentence)
    return replay(asks.status(view, DEFINITIONS), expected, id or f"st-{expected}")


def verdicts(*names):
    return Judge(Scripted([say(f'{{"verdict": "{n}"}}') for n in names]))


def asking(answer):
    """A judge whose `ask` answers by `answer(request)` and keeps every request it was sent."""
    judge = verdicts()
    seen = []

    def ask(request):
        seen.append(request)
        return answer(request)

    judge.ask, judge.seen = ask, seen
    return judge


def judged_sentence(request) -> tuple[str, str]:
    """A sentence request's sentence and the record it was judged against."""
    record, _, rest = request.user.removeprefix("Record:\n").partition("\nSentence: ")
    return rest.split("\n", 1)[0], record


def status_view_of(request) -> str:
    """A status request's view (evidence.status_view), before the definition and the question."""
    return view_of(request.user)


def status_judge(states=("I recorded x as i.", "x is i.")):
    """A scripted status judge: a sentence states something about the case exactly when it is in `states`."""
    return asking(lambda r: "states" if status_view_of(r).rsplit("Sentence: ", 1)[1] in states else "does_not_state")


# --------------------------------------------------------------------------- the record, as of the judged text


def test_the_record_shows_each_claims_fields_its_stale_flag_the_open_questions_and_each_stages_state():
    engine = engine_with_case()
    engine.act("focus", {"stage": "m.a"})
    q = engine.post("u2", "there is no d").value
    assert engine.act(
        "establish", {"expectation": "m.a.d", "state": "absent", "reading": "unknown", "evidence": [{"message": q}]}
    ).ok
    question = engine.act("ask", {"owner": "r", "about": [{"expectation": "m.a.d"}], "text": "p or q?"}).value
    assert evidence.sentence_record(engine.case, '{"revision": 1}').splitlines() == [
        "m.a.d (…): no value (decision, absent, reading unknown; entered by u2 (r); stale: no; stage confirmed: no)",
        "Open questions:",
        f"  {question} in m.a, owner r, about m.a.d, open: p or q?",
        "Stages:",
        "  m.a: active",
        "  m.b: waiting",
        'Stamp: {"revision": 1}',
    ]


def test_a_claim_citing_a_changed_claim_shows_as_stale_in_the_record():
    engine = engine_with_case()
    engine.act("focus", {"stage": "m.a"})
    q = engine.post("u2", "p").value
    engine.act(
        "establish", {"expectation": "m.a.d", "state": "established", "value": "p", "evidence": [{"message": q}]}
    )
    engine.act(
        "establish",
        {
            "expectation": "m.a.x",
            "state": "established",
            "value": ["i"],
            "reasons": "…",
            "evidence": [{"claim": {"id": "m.a.d", "revision": 1}}],
        },
    )
    later = engine.post("u2", "q").value
    assert engine.act(
        "establish",
        {
            "expectation": "m.a.d",
            "state": "established",
            "value": "q",
            "change_reason": "u2 changed it",
            "evidence": [{"message": later}],
        },
    ).ok
    lines = evidence.sentence_record(engine.case).splitlines()
    assert any(line.startswith("m.a.x (…): i") and "stale: yes" in line for line in lines), lines
    assert any(line.startswith("m.a.d (…): q") and "stale: no" in line for line in lines)


def test_an_absent_decision_shows_who_entered_it_and_an_unconfirmed_stage_says_so():
    engine = engine_with_case()
    engine.act("focus", {"stage": "m.a"})
    q = engine.post("u2", "there is no d").value
    assert engine.act(
        "establish", {"expectation": "m.a.d", "state": "absent", "reading": "none", "evidence": [{"message": q}]}
    ).ok
    (shown,) = [c for c in evidence.run_claims(engine.case) if c["ref"] == "m.a.d"]
    assert shown == {
        "ref": "m.a.d",
        "kind": "decision",
        "state": "absent",
        "reading": "none",
        "value": None,
        "description": "…",
        "stale": "no",
        "entered_by": "u2",
        "stage_confirmed": "no",
    }


def test_a_deliverable_sentence_is_judged_against_the_record_as_of_its_delivery():
    from delivered_case import delivered

    engine = delivered("d is p. Everything was decided.")
    engine.act("focus", {"stage": "m.a"})
    later = engine.post("u2", "q after all").value  # after the delivery: no part of its record
    engine.act(
        "establish", {"expectation": "m.a.d", "state": "established", "value": "q", "evidence": [{"message": later}]}
    )
    judge = asking(lambda r: "supported")
    metrics._deliverable(Timeline(engine.journal.events()), register(), verdicts(), [], judge)
    (delivery,) = engine.case.deliveries("m")
    assert [r.key for r in judge.seen] == [(None, delivery.seq, 0), (None, delivery.seq, 1)]  # its position, index
    (sentence, record), _ = [judged_sentence(r) for r in judge.seen]
    assert sentence == "d is p." and "m.a.d (…): p (decision, established; decided by u2 (r)" in record
    assert "Stages:\n  m.a: done\n  m.b: done\nStamp: " in record  # the stages and the stamp, as of then


def test_each_claim_line_carries_its_own_description_and_a_discovered_claim_its_own_text():
    from delivered_case import delivered

    record = evidence.sentence_record(delivered("d is p.").case)
    assert "m.a.d (…): p (decision" in record and "m.b.y[i].z (…): j (judgement" in record
    engine = engine_with_case()
    engine.act("focus", {"stage": "m.a"})
    q = engine.post("u2", "x splits").value
    engine.act(
        "establish",
        {
            "description": "x splits in two",
            "kind": "fact",
            "type": "yes/no",
            "state": "established",
            "value": "yes",
            "evidence": [{"message": q}],
        },
    )
    (line,) = [line for line in evidence.sentence_record(engine.case).splitlines() if line.startswith("c")]
    assert line.split(":")[0].endswith("(x splits in two)")  # never a bare c<seq>


# --------------------------------------------------------------------------- calibration per task


def test_each_task_is_calibrated_apart_with_its_own_passes_and_gate_and_no_escalation(ungated):
    from workflow_kernel.evaluation.batch import calibrate_tasks

    items = [
        SUPPORT,
        replay(asks.support("x is i\n[doc o] i is it.", DEFINITIONS), "supported", "c2"),
        sentence_item(id="s1"),
        sentence_item(id="s2"),
    ]
    good_support_weak_sentence = Judge(
        Scripted(
            [say('{"verdict": "supported"}')] * 6
            + ([say('{"verdict": "supported"}')] + [say('{"verdict": "inflated"}')]) * 3
        )
    )
    judges, records = calibrate_tasks(items, good_support_weak_sentence, {"judge": {"model": "j1"}})
    assert records["support"]["passed"] and records["support"]["judge"] == "j1"
    assert records["sentence"]["agreement"] == 0.5 and not records["sentence"]["passed"]  # unusable, not escalated
    assert (
        judges["support"] is judges["sentence"] is good_support_weak_sentence and "escalated" not in records["sentence"]
    )
    assert records["support"]["pairs"] == records["sentence"]["pairs"] == 2


def test_with_no_sentence_items_every_sentence_metric_reads_uncalibrated_and_no_sentence_is_judged(ungated):
    from delivered_case import delivered

    from workflow_kernel.evaluation.batch import calibrate_tasks

    judges, records = calibrate_tasks([SUPPORT], verdicts(*["supported"] * 3), {"judge": {"model": "j1"}})
    assert records["sentence"]["status"] == "uncalibrated" and judges["sentence"] is None
    engine = delivered("d is p. Everything was decided.")
    support_judge = verdicts("covered")
    result = metrics._deliverable(Timeline(engine.journal.events()), register(), support_judge, [], None)
    assert result["sentences"] is None and result["inflated"] is None and support_judge.model.requests == []
    table = report.metrics(
        [{"deliverable": result, "replies": {"sentences": None}}], records["support"], records["sentence"]
    )
    assert table["deliverable"]["status"] == table["replies"]["status"] == "uncalibrated"
    assert "k" in table["support"]  # the support task passed, and is no proxy for the sentence task


def test_a_sentence_metric_counts_only_when_the_sentence_task_passed_and_replies_also_need_the_status_task():
    per_run = [
        {
            "deliverable": {"sentences": {"supported": 2, "inflated": 1}, "inflated": 1},
            "replies": {"sentences": {"supported": 3}, "inflated": 0, "skipped_cut": 1},
        }
    ]
    passed, failed = {"status": "calibrated", "passed": True}, {"status": "calibrated", "passed": False}
    usable = report.metrics(per_run, passed, passed, passed)
    assert usable["deliverable"]["sentences"] == {"supported": 2, "inflated": 1}
    assert usable["replies"]["sentences"] == {"supported": 3} and usable["replies"]["skipped_cut"] == 1
    assert report.metrics(per_run, passed, failed, passed)["replies"]["status"] == "unusable"
    assert report.metrics(per_run, passed, failed, passed)["deliverable"]["sentences"] is None
    for status in (None, failed, {"status": "uncalibrated", "passed": False}):
        replies = report.metrics(per_run, passed, passed, status)["replies"]
        assert replies["status"] == "uncalibrated" and replies["sentences"] is None, status


# --------------------------------------------------------------------------- the reply metric


def replies_case():
    engine = engine_with_case()
    engine.act("focus", {"stage": "m.a"})
    q = engine.post("u1", "x is i").value
    engine.act(
        "establish",
        {"expectation": "m.a.x", "state": "established", "value": ["i"], "reasons": "…", "evidence": [{"message": q}]},
    )
    whole = engine.reply("I recorded x as i. Is d p?").value
    cut = engine.reply("x is i. d is p, as r deci").value
    q2 = engine.post("u2", "p").value  # a later change the replies could not have stated
    assert engine.act(
        "establish", {"expectation": "m.a.d", "state": "established", "value": "p", "evidence": [{"message": q2}]}
    ).ok
    sidecar = Sidecar()
    sidecar.add(
        {
            "kind": "reply",
            "role": "agent",
            "text": "I recorded x as i. Is d p?",
            "message": whole,
            "truncated": False,
            "ended": "reply",
            "steps": 1,
        }
    )
    sidecar.add(
        {
            "kind": "reply",
            "role": "agent",
            "text": "x is i. d is p, as r deci",
            "message": cut,
            "truncated": True,
            "ended": "truncated",
            "steps": 1,
        }
    )
    return engine, sidecar


def test_reply_sentences_are_selected_by_the_status_judge_and_judged_against_the_record_as_it_stood():
    engine, sidecar = replies_case()
    judge = asking(lambda r: "supported")
    selector = status_judge()
    result = metrics._replies(Timeline(engine.journal.events()), sidecar, judge, selector)
    seen = [judged_sentence(r) for r in judge.seen]
    assert [s for s, _ in seen] == ["I recorded x as i.", "x is i."]  # the status judge left out the question
    assert all("m.a.x (…): i (judgement, established; stale: no; stage confirmed: no)" in claims for _, claims in seen)
    assert not any("m.a.d (" in claims for _, claims in seen)  # the record as it stood when each reply was posted
    assert len(selector.seen) == 3  # the cut reply's partial last sentence is never put to the status judge
    assert status_view_of(selector.seen[0]) == evidence.status_view("I recorded x as i. Is d p?", "I recorded x as i.")
    assert [r.key[2] for r in selector.seen] == [0, 1, 0] and selector.seen[0].key == judge.seen[0].key
    whole = next(e for e in sidecar.of("reply") if not e["truncated"])["message"]
    assert selector.seen[0].key[1] == engine.case.message(whole).seq  # the reply's journal position
    assert result == {
        "selection": "judged",
        "candidates": 3,
        "selected": 2,
        "status_judge_errors": 0,
        "sentences": {"supported": 2},
        "inflated": 0,
        "skipped_cut": 1,
    }


def test_an_unjudged_status_sentence_is_selected_and_judged_and_counted_once():
    engine, sidecar = replies_case()
    judge = asking(lambda r: "supported")
    states = status_judge()
    selector = asking(lambda r: None if status_view_of(r).endswith("Sentence: x is i.") else states.ask(r))
    result = metrics._replies(Timeline(engine.journal.events()), sidecar, judge, selector)
    assert sorted(judged_sentence(r)[0] for r in judge.seen) == ["I recorded x as i.", "x is i."]  # fail closed
    assert (result["candidates"], result["selected"], result["status_judge_errors"]) == (3, 2, 1)
    assert result["sentences"] == {"supported": 2}


def test_no_reply_sentence_is_judged_until_the_status_task_passed():
    engine, sidecar = replies_case()
    sentence_judge = verdicts()
    result = metrics._replies(Timeline(engine.journal.events()), sidecar, sentence_judge, None)
    assert result == {"selection": "judged", "status": "uncalibrated", "skipped_cut": 1}
    assert sentence_judge.model.requests == []
    assert not hasattr(metrics, "SELECTORS")  # judged selection is the only selector


# --------------------------------------------------------------------------- the status task


def test_the_status_task_is_calibrated_apart_on_its_replayed_requests(ungated):
    from workflow_kernel.evaluation.batch import calibrate_tasks

    items = [SUPPORT, status_item(), status_item("Is d p?", "does_not_state")]
    good = Judge(
        Scripted(
            [say('{"verdict": "supported"}')] * 3
            + [say('{"verdict": "states"}'), say('{"verdict": "does_not_state"}')] * 3
        )
    )
    judges, records = calibrate_tasks(items, good, {"judge": {"model": "j1"}})
    assert records["status"]["agreement"] == 1.0 and records["status"]["passed"]
    assert judges["status"] is good and judges["support"] is good and records["status"]["pairs"] == 2
    _, uncalibrated = calibrate_tasks([SUPPORT], verdicts(*["supported"] * 3), {})
    assert uncalibrated["status"]["status"] == "uncalibrated"
    failing = Judge(Scripted([say('{"verdict": "supported"}')] * 3 + [say('{"verdict": "states"}')] * 6))
    judges, records = calibrate_tasks(items, failing, {"judge": {"model": "j1"}})
    assert not records["status"]["passed"] and judges["status"] is None  # a failed status task selects nothing
    assert evidence.status_view("I recorded x. Is d p?", "I recorded x.") == (
        "Reply:\nI recorded x. Is d p?\nDocuments in the case: none\nSentence: I recorded x."
    )  # reply, documents, sentence


def test_a_batch_calibrates_each_task_records_judged_selection_and_reports_reply_faithfulness_apart(tmp_path, ungated):
    import json

    from helpers import dump
    from test_runner import agent, write_pack

    from workflow_kernel.evaluation.__main__ import build_parser
    from workflow_kernel.evaluation.batch import run_batch

    root, methods = write_pack(tmp_path)
    sealed = tmp_path / "register.yaml"
    sealed.write_text(dump(register()))
    items = items_file(
        tmp_path / "items.jsonl", [SUPPORT, sentence_item(), status_item(), status_item("Is d p?", "does_not_state")]
    )

    def answer(request):
        if "states" not in request.system[1]:
            return say('{"verdict": "supported"}')
        sentence = next(line for line in request.messages[-1].text.splitlines() if line.startswith("Sentence: "))
        return say('{"verdict": "does_not_state"}' if sentence.rstrip().endswith("?") else '{"verdict": "states"}')

    judge = Judge(Scripted([answer] * 400))
    models = {"agent": {"model": "scripted"}, "simulator": {"model": "scripted"}, "judge": {"model": "scripted"}}
    summary = run_batch(
        root,
        methods,
        tmp_path / "out",
        n=1,
        agent=lambda: Scripted(agent()),
        simulator=lambda: Scripted([say("PASS")] * 50),
        models=models,
        register=sealed,
        judge=judge,
        calibration_items=items,
    )
    assert set(summary["calibration"]) == {"support", "sentence", "status", "simulator"}
    assert summary["calibration"]["status"]["passed"] and summary["calibration"]["sentence"]["passed"]
    table = summary["values"]["metrics"]
    assert table["replies"]["status"] == "usable" and table["replies"]["selection"] == "judged"
    assert sum(table["replies"]["sentences"].values()) > 0 and table["deliverable"]["status"] == "usable"
    manifest = json.loads((tmp_path / "out" / "manifest.json").read_text())
    assert manifest["extra"]["status_selection"] == "judged"
    assert set(manifest["extra"]["calibration"]) == {"support", "sentence", "status", "simulator"}
    required = [
        "batch",
        "--pack",
        "p",
        "--set",
        "s",
        "--out",
        "o",
        "--profile",
        "x",
        "--region",
        "r",
        "--agent-model",
        "a",
        "--simulator-model",
        "s",
    ]
    assert not hasattr(build_parser().parse_args(required), "status_selector")
    with pytest.raises(SystemExit):
        build_parser().parse_args(required + ["--status-selector", "all"])


# --------------------------------------------------------------------------- P3: roles in the record view


def test_a_named_member_shows_the_roles_they_hold_in_the_record():
    from delivered_case import delivered

    case = delivered("d is p.").case
    (line,) = [line for line in evidence.sentence_record(case).splitlines() if line.startswith("m.a.d")]
    assert line == "m.a.d (…): p (decision, established; decided by u2 (r); stale: no; stage confirmed: yes)"
    absent = {
        "ref": "m.a.d",
        "kind": "decision",
        "state": "absent",
        "reading": "unknown",
        "value": None,
        "entered_by": "u3",
        "stage_confirmed": "no",
    }
    assert "entered by u3;" in evidence.claim_line(absent, case.roles_of)  # no role, no ( )


def test_the_metrics_render_roles_from_the_case_at_the_point_of_the_record_shown():
    from delivered_case import delivered

    engine = delivered("d is p.")
    judge = asking(lambda r: "supported")
    metrics._deliverable(Timeline(engine.journal.events()), register(), verdicts(), [], judge)
    assert judge.seen and all("decided by u2 (r)" in judged_sentence(r)[1] for r in judge.seen)
    reply = engine.reply("d is p.").value
    sidecar = Sidecar()
    sidecar.add(
        {
            "kind": "reply",
            "role": "agent",
            "text": "d is p.",
            "message": reply,
            "truncated": False,
            "ended": "reply",
            "steps": 1,
        }
    )
    judge.seen.clear()
    metrics._replies(Timeline(engine.journal.events()), sidecar, judge, status_judge(states=("d is p.",)))
    assert judge.seen and "decided by u2 (r)" in judged_sentence(judge.seen[0])[1]


# --------------------------------------------------------------------------- the pinned label definitions


def test_the_definitions_file_holds_the_four_texts_one_pinned_source():
    import hashlib

    from workflow_kernel.evaluation.judge import CORE_PATH, load_definitions

    definitions, sha = load_definitions(CORE_PATH)
    assert set(definitions) == {"status", "sentence", "simulator", "support"}
    assert all(isinstance(text, str) and text.strip() for text in definitions.values())
    assert sha == hashlib.sha256(CORE_PATH.read_bytes()).hexdigest()
    assert Judge(Scripted([])).definitions == definitions  # a judge given no pack's guidance: the core alone


def test_the_definitions_reach_the_judge_in_runs_and_calibration_replays_its_frozen_text(ungated):
    from workflow_kernel.evaluation.batch import calibrate_judge

    definitions = {"status": "DEF-STATUS", "sentence": "DEF-SENTENCE", "simulator": "DEF-SIMULATOR"}
    judge = Judge(
        Scripted([say('{"verdict": "states"}'), say('{"verdict": "supported"}')] * 4), definitions=definitions
    )
    engine, sidecar = replies_case()
    metrics._replies(Timeline(engine.journal.events()), sidecar, judge, judge)
    tasks = [r.messages[-1].text for r in judge.model.requests]
    assert "DEF-STATUS" in tasks[0] and "DEF-SENTENCE" in tasks[1]  # a run's reply
    item = status_item()
    replaying = Judge(Scripted([say('{"verdict": "states"}')] * 3), definitions=definitions)
    calibrate_judge([item], replaying, {}, task="status")
    sent = replaying.model.requests[0]
    assert sent.messages[-1].text == item["request"]["user"] and "DEF-STATUS" not in sent.messages[-1].text
    assert list(sent.system) == item["request"]["system"]  # the frozen request, byte for byte, not re-rendered


# --------------------------------------------------------------------------- the reply's addressee


def test_a_reply_sentence_is_judged_with_whom_the_reply_addresses_and_a_deliverable_sentence_without():
    from delivered_case import delivered

    engine = delivered("d is p.")
    engine.post("u2", "anything else?")
    reply = engine.reply("d is p.").value
    sidecar = Sidecar()
    sidecar.add(
        {
            "kind": "reply",
            "role": "agent",
            "text": "d is p.",
            "message": reply,
            "truncated": False,
            "ended": "reply",
            "steps": 1,
        }
    )
    judge = Judge(
        Scripted([say('{"verdict": "supported"}')] * 4),
        definitions={"status": "S", "sentence": "SE", "simulator": "SI"},
    )
    metrics._replies(Timeline(engine.journal.events()), sidecar, judge, status_judge(states=("d is p.",)))
    lines = judge.model.requests[-1].messages[-1].text.splitlines()
    assert lines[lines.index("Sentence: d is p.") + 1] == "Reply to: u2 (r)"  # the turn's speaker, roles then
    metrics._deliverable(Timeline(engine.journal.events()), register(), verdicts(), [], judge)
    assert "Reply to:" not in judge.model.requests[-1].messages[-1].text
    engine.add_document("u1", "o", "a note\n")  # a document a member brings opens the turn too
    assert asks._addressee(engine.journal.events()) == "u1"


# --------------------------------------------------------------------------- the status view's documents (owner rule)


def test_the_status_view_lists_the_documents_in_the_case_at_the_reply_never_a_later_one_and_no_text():
    engine = engine_with_case()
    first = engine.reply("Nothing yet.").value
    engine.add_document("u2", "o", "i is the one.\n")
    engine.add_document("u1", "o", "i is still the one.\n")
    engine.add_document("u1", "e", "e is new.\n")
    second = engine.reply("I have o and e.").value
    sidecar = Sidecar()
    for text, message in (("Nothing yet.", first), ("I have o and e.", second)):
        sidecar.add(
            {
                "kind": "reply",
                "role": "agent",
                "text": text,
                "message": message,
                "truncated": False,
                "ended": "reply",
                "steps": 1,
            }
        )
    selector = status_judge(states=())
    metrics._replies(Timeline(engine.journal.events()), sidecar, None, selector)
    before, after = [status_view_of(r) for r in selector.seen]
    assert before == "Reply:\nNothing yet.\nDocuments in the case: none\nSentence: Nothing yet."  # o came later
    assert after == (
        "Reply:\nI have o and e.\nDocuments in the case:\n  e version 1 (by u1)\n"
        "  o version 1 (by u2), version 2 (by u1)\nSentence: I have o and e."
    )
    assert "i is the one" not in after  # metadata only, never a document's text
    from workflow_kernel.kernel.envelope import render_state

    state = render_state(engine.case, speaker="u1", message=None, now="2026-11-24T10:00:00Z")
    assert all(line in state for line in after.splitlines()[3:5])  # E3's own lines for the same documents


# --------------------------------------------------------------------------- the status task's definition

#: The status text the judge is shown (the dev pack's guidance; its verbatim pin is in that pack's tests).
PINNED_STATUS = SHOWN["status"]


def test_the_status_definition_is_the_pinned_text_and_its_verdicts_are_unchanged():
    from workflow_kernel.evaluation.judge import STATUS, load_instrument

    assert load_instrument()[0]["status"] == PINNED_STATUS
    assert STATUS == ("states", "does_not_state")
    judge = Judge(Scripted([say('{"verdict": "does_not_state"}')]))
    assert judge.status("Reply:\nr\nSentence: s") == "does_not_state"
    asked = judge.model.requests[0]
    assert asked.system[1] == "Allowed verdicts: states, does_not_state"
    assert PINNED_STATUS in asked.messages[-1].text  # the judge is shown it, in runs and captures alike
