"""The acceptance-audit sampler and the not-assessable classes: seeded full permutations of each task's
captured requests, a blind export with its key file apart, extension rounds of 10 while a class is below 8 labels,
the sentence task following the status labels, the comparison per task and class, and calibration's class gates
applied as written, a gated class under 8 items refused, a not-assessable class reported beside its metrics."""

import json
import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "clauses"))
sys.path.insert(0, str(Path(__file__).parent))

from placeholder_pack import index_over  # noqa: E402

from workflow_kernel.evaluation import report  # noqa: E402
from workflow_kernel.evaluation import sample as sampler  # noqa: E402
from workflow_kernel.evaluation.capture import canonical  # noqa: E402
from workflow_kernel.evaluation.requests import ALLOWED  # noqa: E402

#: Each task's definition-text hash (sample.text_hashes), as the requests were rendered.
DEFS = {"support": "a" * 64, "status": "b" * 64, "sentence": "c" * 64, "simulator": "d" * 64}


def head():
    """The head instrument: its version (capture's "instrument") and each task's text hash, of the assembled texts;
    and the guidance file's SHA-256, which an old key file records as its whole-file "definitions"."""
    from workflow_kernel.evaluation.judge import load_instrument

    texts, instrument = load_instrument()
    return instrument, sampler.text_hashes(texts), instrument["guidance"]


INSTRUMENT, HEAD, WHOLE = head()


def placeholder_head(pack):
    """A placeholder pack's instrument, as the sample command loads it from the pack's index, and its text hashes."""
    from workflow_kernel.evaluation.judge import load_instrument

    texts, instrument = load_instrument(pack / "judge" / "guidance.yaml")
    return instrument, sampler.text_hashes(texts)


def changed(task):
    """DEFS with one task's text amended."""
    return dict(DEFS, **{task: "e" * 64})


def draw(captured, seed, sizes, keys=None, labels=None, definitions=DEFS, redraw=None, with_sentences=False):
    return sampler.draw(
        captured, seed, sizes, keys, labels, definitions=definitions, redraw=redraw, with_sentences=with_sentences
    )


def entry(question, run, position, sub=0, batch="b"):
    return {
        "question": question,
        "key": {"batch": batch, "run": run, "position": position, "sub": sub},
        "request": {
            "system": ["p", f"Allowed verdicts: {', '.join(ALLOWED[question])}"],
            "user": f"{question} {run}/{position}/{sub}",
        },
    }


def captured(support=30, replies=30, deliveries=3, simulator=12, batch="b"):
    """A batch's captured requests: support items, reply sentences (a status and a sentence request under each key),
    deliverable sentences (a sentence request with no status one), and simulator items."""
    out = [entry("support", 1 + i % 2, 100 + i, batch=batch) for i in range(support)]
    for i in range(replies):
        out += [entry("status", 1, 200 + i, 0, batch), entry("sentence", 1, 200 + i, 0, batch)]
    out += [entry("sentence", 2, 900, i, batch) for i in range(deliveries)]
    out += [entry("simulator", 2, 300 + i, batch=batch) for i in range(simulator)]
    random.Random(0).shuffle(out)  # capture's order is canonical; the sampler sorts anyway
    return out


def key_of(e):
    k = e["key"]
    return [k["batch"], k["run"], k["position"], k["sub"]]


def test_a_tasks_order_is_a_full_seeded_permutation_of_its_frame_in_canonical_order():
    pool = captured()
    frame = sorted((e for e in pool if e["question"] == "support"), key=canonical)
    assert sampler.frame(pool, "support") == frame
    for task, index in (("support", 0), ("status", 1), ("simulator", 3)):
        mine = sampler.frame(pool, task)
        assert sampler.order(pool, 7, task) == random.Random(7 + index).sample(mine, len(mine))
        assert sorted(map(canonical, sampler.order(pool, 7, task))) == list(map(canonical, mine))  # all of it
    assert sampler.TASK_INDEX == {"support": 0, "status": 1, "sentence": 2, "simulator": 3}


def test_several_batches_give_one_frame_per_task_in_canonical_key_order_batch_first():
    five, four = captured(support=6, replies=4, batch="batch-5"), captured(support=5, replies=3, batch="batch-4")
    union = five + four  # in any order: the frame sorts them
    frame = sampler.frame(union, "support")
    assert [e["key"]["batch"] for e in frame] == ["batch-4"] * 5 + ["batch-5"] * 6  # batch first, by folder name
    assert [key_of(e) for e in frame] == sorted(key_of(e) for e in frame)  # then run, position and sub
    assert sampler.order(union, 7, "support") == random.Random(7).sample(frame, len(frame))  # one permutation
    assert draw(five + four, 7, {"support": 4, "status": 3}) == draw(
        four + five, 7, {"support": 4, "status": 3}
    )  # the same seed gives the same sample of the union
    export, keys = draw(union, 7, {"support": 11})
    assert sorted(k["key"] for k in keys) == sorted(key_of(e) for e in frame)  # each item keyed with its batch
    _, first = draw(union, 7, {"status": 7})
    _, second = draw(union, 7, {}, first, {k["id"]: "states" for k in first})
    sentence = sorted(k["key"] for k in second if k["task"] == "sentence")
    assert sentence == sorted(
        [
            *[k["key"] for k in first],
            *[key_of(e) for e in union if e["question"] == "sentence" and e["key"]["position"] == 900],
        ]
    )  # pairing per batch


def test_a_key_file_keeps_a_keys_extra_fields_and_compare_keeps_to_its_batch():
    marked = entry("simulator", 1, 40, 1)
    marked["key"]["source"] = "journal"
    _, (key,) = draw([marked], 7, {"simulator": 1})
    assert key["key"] == ["b", 1, 40, 1] and key["extra"] == {"source": "journal"}
    _, keys = draw(captured(support=8, batch="batch-4") + captured(support=8, batch="batch-5"), 7, {"support": 16})
    labels = {k["id"]: "supported" for k in keys}
    judged = [
        {"kind": "judgement", "question": "support", "key": k["key"][1:], "verdict": "supported"}
        for k in keys
        if k["key"][0] == "batch-5"
    ]
    whole = sampler.compare(judged, keys, labels, gates())["support"]
    assert whole["n"] == 16  # with no batch named, batch-4's keys falsely match batch-5's records
    alone = sampler.compare(judged, keys, labels, gates(), batch="batch-5")["support"]
    assert (alone["n"], alone["unjudged"]) == (8, 0)


def test_round_one_takes_the_first_n_of_each_order_into_a_blind_export_and_a_key_file_apart():
    pool = captured()
    export, keys = draw(pool, 7, {"support": 5, "status": 4, "simulator": 3})
    assert [k["task"] for k in keys] == ["support"] * 5 + ["status"] * 4 + ["simulator"] * 3
    for task, size in (("support", 5), ("status", 4), ("simulator", 3)):
        assert [k["key"] for k in keys if k["task"] == task] == [key_of(e) for e in sampler.order(pool, 7, task)[:size]]
        assert [k["order"] for k in keys if k["task"] == task] == list(range(size))
    assert all(set(e) == {"id", "task", "request"} for e in export)  # no key, no verdict
    assert [e["id"] for e in export] == [k["id"] for k in keys] and len({k["id"] for k in keys}) == 12
    assert {k["round"] for k in keys} == {1}
    by_id = {e["id"]: e["request"] for e in export}
    assert all(
        by_id[k["id"]] == next(e["request"] for e in pool if key_of(e) == k["key"] and e["question"] == k["task"])
        for k in keys
    )
    with pytest.raises(ValueError, match="the sentence task is not sized"):
        draw(pool, 7, {"sentence": 3})
    assert draw(pool, 7, {"support": 5}) == draw(pool, 7, {"support": 5})  # the seed decides it


def labelled(keys, pattern):
    """Labels for the drawn ids: each task's labels cycle through `pattern[task]`."""
    out = {}
    for task, cycle in pattern.items():
        mine = [k for k in keys if k["task"] == task]
        out.update({k["id"]: cycle[i % len(cycle)] for i, k in enumerate(mine)})
    return out


def test_a_later_round_extends_a_short_class_by_the_next_10_and_adds_the_sentence_stage():
    pool = captured()
    _, first = draw(pool, 7, {"support": 16, "status": 10, "simulator": 3})
    labels = labelled(
        first,
        {
            "support": ["supported", "unsupported"],
            "status": ["states", "does_not_state"],
            "simulator": ["within_brief"],
        },
    )
    export, second = draw(pool, 7, {}, first, labels)
    assert {k["round"] for k in second} == {2}
    support = [k for k in second if k["task"] == "support"]
    assert support == []  # 8 of each class: nothing short
    status = [k for k in second if k["task"] == "status"]
    assert [k["order"] for k in status] == list(range(10, 20))  # 5 of each class: the next 10 of its order
    assert [k["key"] for k in status] == [key_of(e) for e in sampler.order(pool, 7, "status")[10:20]]
    simulator = [k for k in second if k["task"] == "simulator"]
    assert [k["order"] for k in simulator] == list(range(3, 12))  # the rest of the frame: exhausted at 12
    sentence = [k for k in second if k["task"] == "sentence"]
    stated = [k["key"] for k in first if k["task"] == "status" and labels[k["id"]] == "states"]
    deliverable = [key_of(e) for e in pool if e["question"] == "sentence" and e["key"]["position"] == 900]
    assert sorted(k["key"] for k in sentence) == sorted(stated + deliverable)  # every deliverable sentence, and
    assert all(k["order"] is None for k in sentence)  # the reply sentences of the status items sealed states
    assert not {k["id"] for k in second} & {k["id"] for k in first}


def test_the_sentence_task_extends_the_status_order_and_never_draws_a_sentence_twice():
    pool = captured()
    _, first = draw(pool, 7, {"status": 10})
    labels = {k["id"]: "states" if i < 8 else "does_not_state" for i, k in enumerate(first)}
    _, second = draw(pool, 7, {}, first, labels)
    assert [k["task"] for k in second if k["task"] != "sentence"] == ["status"] * 10  # does_not_state is 2: short
    labels.update(labelled(second, {"status": ["states", "does_not_state"], "sentence": ["supported"]}))
    _, third = draw(pool, 7, {}, first + second, labels)
    status = [k for k in third if k["task"] == "status"]
    assert [k["order"] for k in status] == list(range(20, 30))  # the sentence classes short: the status order, once
    drawn = [k["key"] for k in second + third if k["task"] == "sentence"]
    assert len(drawn) == len({tuple(k) for k in drawn})  # each sentence drawn once
    newly = [k["key"] for k in second if k["task"] == "status" and labels[k["id"]] == "states"]
    assert sorted(k["key"] for k in third if k["task"] == "sentence") == sorted(newly)  # the newly sealed states


def test_each_tasks_ids_are_salted_with_that_tasks_definition_text():
    import hashlib

    from workflow_kernel.evaluation.judge import load_instrument

    texts = load_instrument()[0]
    assert sampler.text_hashes(texts) == {
        t: hashlib.sha256(texts[t].encode()).hexdigest() for t in ("support", "status", "sentence", "simulator")
    }
    pool, sizes = captured(), {"support": 6, "status": 4, "simulator": 3}
    export, keys = draw(pool, 7, sizes)
    assert (export, keys) == draw(pool, 7, sizes)  # the same seed, round and task texts: the same ids
    assert all(k["definition_sha256"] == DEFS[k["task"]] for k in keys)
    assert all(set(e) == {"id", "task", "request"} for e in export)  # the export carries no hash
    _, amended = draw(pool, 7, sizes, definitions=changed("status"))
    old = {t: [k["id"] for k in keys if k["task"] == t] for t in ("support", "status", "simulator")}
    new = {t: [k["id"] for k in amended if k["task"] == t] for t in ("support", "status", "simulator")}
    assert old["support"] == new["support"] and old["simulator"] == new["simulator"]  # only status relabelled
    assert not set(old["status"]) & set(new["status"])
    assert [k["key"] for k in amended] == [k["key"] for k in keys]  # the same items


def test_a_later_round_proceeds_for_unchanged_tasks_and_refuses_a_changed_one():
    pool = captured()
    _, first = draw(pool, 7, {"support": 4, "status": 10})
    labels = {k["id"]: "supported" if k["task"] == "support" else "states" for k in first}
    assert sampler.stale_tasks(first, changed("support"), {}) == {
        "support": "its definition text changed since the rounds it builds on: redraw it afresh"
    }
    _, second = draw(pool, 7, {}, first, labels, definitions=changed("support"))
    assert not [k for k in second if k["task"] == "support"]  # support is short, but refused: never extended
    assert [k["order"] for k in second if k["task"] == "status"] == list(range(10, 20))  # status proceeds
    assert any(k["task"] == "sentence" for k in second)  # and so does the sentence stage


def test_the_sentence_stage_is_refused_when_the_status_or_sentence_text_changed():
    pool = captured()
    _, first = draw(pool, 7, {"status": 10})
    labels = {k["id"]: "states" for k in first}
    assert sampler.stale_tasks(first, changed("status"), {}) == {
        "status": "its definition text changed since the rounds it builds on: redraw it afresh",
        "sentence": "the status text changed since the rounds whose labels it reads",
    }
    _, second = draw(pool, 7, {}, first, labels, definitions=changed("status"))
    assert second == []  # status refused, so the sentence stage it feeds is too
    _, staged = draw(pool, 7, {}, first, labels)
    labels.update({k["id"]: "supported" for k in staged if k["task"] == "sentence"})
    assert "sentence" in sampler.stale_tasks(first + staged, changed("sentence"), {})
    _, third = draw(pool, 7, {}, first + staged, labels, definitions=changed("sentence"))
    assert not [k for k in third if k["task"] == "sentence"]
    labels.update({k["id"]: "supported" for k in staged if k["task"] == "sentence"})
    _, held = draw(pool, 7, {}, first + staged, labels, definitions=changed("status"))
    assert held == []  # the sentence items exist, but status changed: neither is extended
    _, afresh = draw(pool, 7, {}, first + staged, labels, definitions=changed("status"), redraw={"status": 4})
    assert [k["order"] for k in afresh if k["task"] == "status"] == [0, 1, 2, 3]  # its first N alone, unextended


def test_a_changed_task_is_redrawn_afresh_and_the_other_tasks_labels_stay_valid():
    pool = captured()
    _, first = draw(pool, 7, {"support": 4, "status": 10})
    labels = {k["id"]: "supported" if k["task"] == "support" else "states" for k in first}
    amended = changed("support")
    _, redrawn = draw(pool, 7, {}, first, labels, definitions=amended, redraw={"support": 4})
    fresh = [k for k in redrawn if k["task"] == "support"]
    assert [k["key"] for k in fresh] == [k["key"] for k in first if k["task"] == "support"]  # its first N again
    assert [k["order"] for k in fresh] == [0, 1, 2, 3] and {k["round"] for k in redrawn} == {2}
    assert not {k["id"] for k in fresh} & {k["id"] for k in first}  # new ids under the new hash
    assert all(k["definition_sha256"] == amended["support"] for k in fresh)
    assert [k["order"] for k in redrawn if k["task"] == "status"] == list(range(10, 20))  # status extends as usual
    assert sampler.stale_tasks(first + redrawn, amended, {}) == {}  # the old support rows are superseded
    assert sampler.Drawn(first + redrawn, amended).by_task["support"] == fresh  # and count for nothing
    labels.update({k["id"]: "supported" for k in fresh})
    _, later = draw(pool, 7, {}, first + redrawn, labels, definitions=amended)
    assert [k["order"] for k in later if k["task"] == "support"] == list(range(4, 14))  # from the fresh rows on
    stated = sorted(k["key"] for k in first if k["task"] == "status")  # status's round-1 labels stay valid
    assert stated == sorted(k["key"] for k in redrawn if k["task"] == "sentence" and k["key"][2] != 900)


def test_round_one_with_sentences_draws_each_sampled_status_items_reply_sentence_and_every_deliverable():
    pool = captured()
    _, keys = draw(pool, 7, {"status": 6}, with_sentences=True)
    status = [k["key"] for k in keys if k["task"] == "status"]
    sentence = [k for k in keys if k["task"] == "sentence"]
    deliverable = sorted(key_of(e) for e in pool if e["question"] == "sentence" and e["key"]["position"] == 900)
    assert sorted(k["key"] for k in sentence) == sorted(status + deliverable)  # exactly these, whatever the labels
    assert all(k["status_key"] == k["key"] for k in sentence if k["key"] in status)  # mapped to its status item
    assert not any("status_key" in k for k in sentence if k["key"] in deliverable)  # a deliverable has none
    assert all(k["definition_sha256"] == DEFS["sentence"] and k["with_status"] for k in sentence)
    _, without = draw(pool, 7, {"status": 6})
    assert not [k for k in without if k["task"] == "sentence"]  # without the flag, round 1 is as before
    assert [k for k in keys if k["task"] != "sentence"] != [] and [k["id"] for k in keys if k["task"] == "status"] == [
        k["id"] for k in without if k["task"] == "status"
    ]  # the status sample and its ids unchanged


def test_discarded_sentence_items_never_reach_the_class_counts_or_the_comparison():
    pool = captured()
    _, keys = draw(pool, 7, {"status": 6}, with_sentences=True)
    status = [k for k in keys if k["task"] == "status"]
    labels = {k["id"]: "states" if i % 2 == 0 else "does_not_state" for i, k in enumerate(status)}
    labels.update({k["id"]: "supported" for k in keys if k["task"] == "sentence"})
    stated = {tuple(k["key"]) for k in status if labels[k["id"]] == "states"}
    sentence = [k for k in keys if k["task"] == "sentence"]
    keep = [k for k in sentence if "status_key" not in k or tuple(k["status_key"]) in stated]
    assert 0 < len(keep) < len(sentence)
    assert [k["id"] for k in sampler.kept(keys, labels) if k["task"] == "sentence"] == [k["id"] for k in keep]
    assert sampler.class_counts(keys, labels)["sentence"]["supported"] == len(keep)
    judged = [
        {"kind": "judgement", "question": "sentence", "key": k["key"][1:], "verdict": "supported"} for k in sentence
    ]
    judged.append({"kind": "judgement", "question": "match", "key": [1, 900, 0, {"trap": 0}], "verdict": "no"})
    result = sampler.compare(judged, keys, labels, gates())["sentence"]
    assert (result["n"], result["discarded"]) == (len(keep), len(sentence) - len(keep))  # a hidden-gap key is skipped


def test_an_extension_round_draws_the_new_status_items_sentence_items_with_them():
    pool = captured()
    _, first = draw(pool, 7, {"status": 10}, with_sentences=True)
    labels = {k["id"]: "states" for k in first if k["task"] == "status"}  # does_not_state short: status extends
    labels.update({k["id"]: "supported" for k in first if k["task"] == "sentence"})
    _, second = draw(pool, 7, {}, first, labels)
    new = [k["key"] for k in second if k["task"] == "status"]
    assert [k["order"] for k in second if k["task"] == "status"] == list(range(10, 20))
    drawn = [k["key"] for k in second if k["task"] == "sentence"]
    assert sorted(drawn) == sorted(new) and all(k.get("with_status") for k in second if k["task"] == "sentence")
    everything = [tuple(k["key"]) for k in first + second if k["task"] == "sentence"]
    assert len(everything) == len(set(everything))  # never a sentence item twice


def test_key_files_with_only_a_whole_file_hash_are_refused():
    pool = captured()
    _, first = draw(pool, 7, {"support": 4})
    whole = [dict({k: v for k, v in row.items() if k != "definition_sha256"}, definitions="f" * 64) for row in first]
    with pytest.raises(ValueError, match="record no per-task text hash"):
        draw(pool, 7, {}, whole, {k["id"]: "supported" for k in whole})


def test_the_labels_name_drawn_ids_with_their_tasks_verdicts_and_one_label_each(tmp_path):
    _, keys = draw(captured(), 7, {"support": 2})
    assert sampler.label_problems(keys, {keys[0]["id"]: "supported"}) == []
    assert sampler.label_problems(keys, {"x": "supported", keys[1]["id"]: "states"}) == [
        "label for x: no key file draws it",
        f"label for {keys[1]['id']}: 'states' is none of support's supported, unsupported",
    ]
    path = tmp_path / "labels.jsonl"
    path.write_text(json.dumps({"id": "a", "label": "supported"}) + "\n" + json.dumps({"id": "b", "label": "x"}) + "\n")
    assert sampler.read_labels(path) == {"a": "supported", "b": "x"}
    path.write_text(json.dumps({"id": "a", "label": "supported"}) + "\n" + json.dumps({"id": "a", "label": "x"}) + "\n")
    with pytest.raises(ValueError, match="a is labelled twice"):
        sampler.read_labels(path)


def test_a_round_is_written_once_and_never_overwritten(tmp_path):
    export, keys = draw(captured(), 7, {"support": 2})
    paths = sampler.write(tmp_path / "audit", 1, export, keys)
    assert [p.name for p in paths] == ["round-1.export.jsonl", "round-1.keys.jsonl"]
    assert sampler.read_rows(paths[0]) == export and sampler.read_rows(paths[1]) == keys
    with pytest.raises(FileExistsError, match="round 1 is already written"):
        sampler.write(tmp_path / "audit", 1, export, keys)


def gates(**support):
    table = {task: dict.fromkeys(labels, "not assessable") for task, labels in ALLOWED.items()}
    table["support"].update(support)
    return table


def test_compare_gives_agreement_per_task_and_class_with_classes_under_8_not_assessable():
    pool = captured()
    _, keys = draw(pool, 7, {"support": 14})
    labels = {k["id"]: "supported" if i < 9 else "unsupported" for i, k in enumerate(keys)}
    judged = [
        {"kind": "judgement", "question": "support", "key": k["key"][1:], "verdict": labels[k["id"]]} for k in keys[:13]
    ]
    judged[0] = dict(judged[0], verdict="unsupported")  # one supported item judged wrong
    judged.append({"kind": "judgement", "question": "support", "key": ["calibration-id"], "verdict": "supported"})
    result = sampler.compare(judged, keys, labels, gates(supported=0.85, unsupported=0.75))["support"]
    assert (result["n"], result["unjudged"], result["agreement"]) == (13, 1, 12 / 13)  # the last item never judged
    assert result["classes"]["supported"] == {
        "n": 9,
        "agreement": 8 / 9,
        "minimum": 0.85,
        "met": True,
        "status": "assessed",
    }
    assert result["classes"]["unsupported"]["status"] == "not assessable (n=4)"
    assert not result["classes"]["unsupported"]["met"] and result["passed"]  # overall and every assessed class
    strict = sampler.compare(judged, keys, labels, gates(supported=0.9))["support"]
    assert not strict["passed"]


# --------------------------------------------------------------------------- not-assessable classes in the report


def test_a_refused_calibration_is_shown_beside_its_metric_and_a_not_assessable_class_with_it():
    refused = {"task": "support", "status": "refused", "refused": ["…"], "pairs": 3, "passed": False}
    assert report.shown(refused) == refused and report.shown(None) == "uncalibrated"
    assert report.shown({"task": "support", "status": "uncalibrated", "pairs": 0, "passed": False}) == "uncalibrated"
    calibrated = {
        "status": "calibrated",
        "agreement": 1.0,
        "passed": True,
        "not_assessable": ["unsupported: not assessable (n=3)"],
    }
    per_run = [{"support": {"k": 1, "n": 1}, "asks": {"first_round": {"k": 0, "n": 0}, "rounds": []}}]
    table = report.metrics(per_run, calibrated)
    assert table["support"]["calibration"]["not_assessable"] == ["unsupported: not assessable (n=3)"]
    assert report.metrics(per_run, refused)["support"] == {
        "status": "unusable",
        "n": 1,
        "unjudged": 0,
        "calibration": refused,
        "gates": ["support refused: …"],
    }


# --------------------------------------------------------------------------- the commands


def test_the_sample_command_writes_a_round_and_compare_reads_the_batchs_verdicts(tmp_path, monkeypatch, capsys):
    from test_runner import write_pack

    import workflow_kernel.evaluation.capture as capturing
    from workflow_kernel.evaluation.__main__ import main
    from workflow_kernel.evaluation.records import Sidecar

    root, methods = write_pack(tmp_path)
    pack = index_over(methods.parent)
    instrument, hashes = placeholder_head(pack)
    pool = captured()
    monkeypatch.setattr(
        capturing, "capture", lambda batch, pack, register=None: {"requests": pool, "instrument": instrument}
    )
    common = [
        "sample",
        "--batch",
        str(tmp_path / "b"),
        "--pack",
        str(pack),
        "--set",
        str(root),
        "--seed",
        "7",
        "--out",
        str(tmp_path / "audit"),
    ]
    assert main(common + ["--size", "support=3", "--size", "status=2"]) == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed["round"] == 1 and printed["drawn"] == {"support": 3, "status": 2}
    assert (printed["instrument"], printed["definition_sha256"]) == (instrument, hashes)  # the salts, printed
    assert main(common[:-1] + [str(tmp_path / "parallel"), "--size", "status=2", "--with-sentences"]) == 0
    assert json.loads(capsys.readouterr().out)["drawn"]["sentence"] == 2 + 3  # 2 reply sentences, 3 deliverables
    keys = sampler.read_rows(tmp_path / "audit" / "round-1.keys.jsonl")
    assert keys == draw(pool, 7, {"support": 3, "status": 2}, definitions=hashes)[1]
    assert main(common + ["--size", "support=3"]) == 1  # round 1 again: never overwritten
    assert "already written" in capsys.readouterr().out
    labels = tmp_path / "labels.jsonl"
    labels.write_text("".join(json.dumps({"id": k["id"], "label": ALLOWED[k["task"]][0]}) + "\n" for k in keys))
    later = common + ["--keys", str(tmp_path / "audit" / "round-1.keys.jsonl"), "--labels", str(labels)]
    assert main(later + ["--size", "support=3"]) == 1  # a later round gives no sizes
    capsys.readouterr()
    assert main(later) == 0 and json.loads(capsys.readouterr().out)["round"] == 2
    stale = tmp_path / "stale.keys.jsonl"  # round 1 as if support's text had since changed
    stale.write_text(
        "".join(json.dumps(dict(k, definition_sha256="e" * 64) if k["task"] == "support" else k) + "\n" for k in keys)
    )
    again = common + ["--keys", str(stale), "--labels", str(labels), "--out", str(tmp_path / "amended")]
    assert main(again) == 0
    printed = json.loads(capsys.readouterr().out)
    assert set(printed["refused"]) == {"support"} and "support" not in printed["drawn"]
    assert main(again[:-2] + ["--out", str(tmp_path / "redrawn"), "--redraw", "support=3"]) == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed["refused"] == {} and printed["drawn"]["support"] == 3  # drawn afresh under the head text
    whole = tmp_path / "whole.keys.jsonl"  # a key file from before the per-task salt: superseded
    whole.write_text(
        "".join(
            json.dumps(dict({k: v for k, v in key.items() if k != "definition_sha256"}, definitions=WHOLE)) + "\n"
            for key in keys
        )
    )
    assert main(common[:-1] + [str(tmp_path / "old"), "--keys", str(whole), "--labels", str(labels)]) == 1
    assert "record no per-task text hash" in capsys.readouterr().out and not (tmp_path / "old").exists()
    monkeypatch.setattr(
        capturing,
        "capture",
        lambda batch, pack, register=None: {"requests": pool, "instrument": dict(instrument, guidance="e" * 64)},
    )
    assert main(common[:-1] + [str(tmp_path / "rerendered"), "--size", "support=3"]) == 1
    assert "other than head's" in capsys.readouterr().out and not (tmp_path / "rerendered").exists()
    (tmp_path / "b").mkdir()
    judged = Sidecar(tmp_path / "b" / "judge.jsonl")
    for k in keys:
        judged.add({"kind": "judgement", "question": k["task"], "key": k["key"][1:], "verdict": ALLOWED[k["task"]][0]})
    assert (
        main(
            [
                "compare",
                "--pack",
                str(index_over(tmp_path / "index")),
                "--batch",
                str(tmp_path / "b"),
                "--keys",
                str(tmp_path / "audit" / "round-1.keys.jsonl"),
                "--labels",
                str(labels),
            ]
        )
        == 0
    )
    result = json.loads(capsys.readouterr().out)
    assert result["tasks"]["support"]["agreement"] == 1.0 and result["tasks"]["status"]["n"] == 2
    labels.write_text(json.dumps({"id": "nobody", "label": "supported"}) + "\n")
    assert (
        main(
            [
                "compare",
                "--pack",
                str(index_over(tmp_path / "index")),
                "--batch",
                str(tmp_path / "b"),
                "--keys",
                str(tmp_path / "audit" / "round-1.keys.jsonl"),
                "--labels",
                str(labels),
            ]
        )
        == 1
    )
    assert "no key file draws it" in capsys.readouterr().out


def test_the_sample_command_draws_one_frame_over_every_batch_it_is_given(tmp_path, monkeypatch, capsys):
    from test_runner import write_pack

    import workflow_kernel.evaluation.capture as capturing
    from workflow_kernel.evaluation.__main__ import main

    root, methods = write_pack(tmp_path)
    pack = index_over(methods.parent)
    instrument, hashes = placeholder_head(pack)
    by_batch = {"batch-4": captured(support=5, batch="batch-4"), "batch-5": captured(support=6, batch="batch-5")}
    monkeypatch.setattr(
        capturing,
        "capture",
        lambda batch, pack, register=None: {"requests": by_batch[batch.name], "instrument": instrument},
    )
    common = [
        "sample",
        "--pack",
        str(pack),
        "--set",
        str(root),
        "--seed",
        "7",
        "--size",
        "support=11",
    ]
    assert (
        main(
            common
            + [
                "--batch",
                str(tmp_path / "batch-5"),
                "--batch",
                str(tmp_path / "batch-4"),
                "--out",
                str(tmp_path / "audit"),
            ]
        )
        == 0
    )
    keys = sampler.read_rows(tmp_path / "audit" / "round-1.keys.jsonl")
    assert keys == draw(by_batch["batch-4"] + by_batch["batch-5"], 7, {"support": 11}, definitions=hashes)[1]
    assert {k["key"][0] for k in keys} == {"batch-4", "batch-5"}
    from workflow_kernel.evaluation.records import Sidecar

    (tmp_path / "batch-5").mkdir()
    judged = Sidecar(tmp_path / "batch-5" / "judge.jsonl")
    for k in keys:  # a record for every key's (run, position, sub): batch-4's keys share them
        judged.add({"kind": "judgement", "question": "support", "key": k["key"][1:], "verdict": "supported"})
    labels = tmp_path / "labels.jsonl"
    labels.write_text("".join(json.dumps({"id": k["id"], "label": "supported"}) + "\n" for k in keys))
    capsys.readouterr()
    assert (
        main(
            [
                "compare",
                "--pack",
                str(index_over(tmp_path / "index")),
                "--batch",
                str(tmp_path / "batch-5"),
                "--keys",
                str(tmp_path / "audit" / "round-1.keys.jsonl"),
                "--labels",
                str(labels),
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["tasks"]["support"]["n"] == 6  # batch-5's keys alone
    capsys.readouterr()
    assert (
        main(
            common
            + [
                "--batch",
                str(tmp_path / "a" / "batch-4"),
                "--batch",
                str(tmp_path / "batch-4"),
                "--out",
                str(tmp_path / "other"),
            ]
        )
        == 1
    )
    assert "share one" in capsys.readouterr().out and not (tmp_path / "other").exists()


def test_the_rates_command_runs_the_regression_test_against_a_reference_batch(tmp_path, monkeypatch, capsys):
    import workflow_kernel.evaluation.rates as rates
    from workflow_kernel.evaluation.__main__ import main

    def fake(batch):
        k = 30 if batch.name == "held" else 0
        per_run = [{key: {"k": k, "n": 100, "unclassified": 0} for key, *_ in rates.RATES}] * 3
        return {"batch": str(batch), "dev_evidence_rates": rates.pooled(per_run)}

    monkeypatch.setattr(rates, "batch_rates", fake)
    assert main(["rates", "--batch", str(tmp_path / "held"), "--reference", str(tmp_path / "ref")]) == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed["regressions"]["truncation"]["regressed"] is True and set(printed) == {
        "held",
        "reference",
        "regressions",
    }
    assert main(["rates", "--batch", str(tmp_path / "held")]) == 0
    assert "regressions" not in json.loads(capsys.readouterr().out)
