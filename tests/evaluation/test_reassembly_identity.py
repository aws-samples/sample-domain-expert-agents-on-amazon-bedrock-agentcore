"""Re-assembly keeps an item on the very unit it was labelled on (sample.reassemble): a status or sentence item is
joined to its reply and to its sentence's text, never to its index, which head's splitter may have shifted; a support
or simulator item, whose key cannot shift, is joined to its key and its unit's text is checked too. A unit head no
longer has is "gone", one it has twice "ambiguous"; nothing is ever rebuilt onto another unit."""

import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "clauses"))
sys.path.insert(0, str(Path(__file__).parent))

from registers import DEFINITIONS  # noqa: E402

from workflow_kernel.evaluation import evidence  # noqa: E402
from workflow_kernel.evaluation import requests as asks  # noqa: E402
from workflow_kernel.evaluation import sample as sampler  # noqa: E402

#: The texts an older instrument showed: each still begins with its task's first label, as every version does.
OLDER = {
    "status": "states: an older status text.",
    "sentence": "supported: an older sentence text.",
    "support": "supported: an older support text.",
    "simulator": "within_brief: an older simulator text.",
}
#: A reply whose list marker an older splitter cut as a sentence of its own; head's joins it to the sentence it opens.
REPLY = "1.\nThe date is set. It holds. Thanks."
#: The reply's sentences as the items were drawn: the older segmentation, by index.
OLD = ["1.", "The date is set.", "It holds.", "Thanks."]
RECORD = "m.a.x (…): i (judgement, established; stale: no; stage confirmed: no)"


def captured_reply(reply: str = REPLY, position: int = 7) -> list[dict]:
    """Head's capture of one reply: a status and a sentence request for each sentence its splitter cuts now."""
    out = []
    for i, text in enumerate(evidence.sentences(reply)):
        key = {"batch": "b", "run": 1, "position": position, "sub": i}
        status = asks.status(evidence.status_view(reply, text), DEFINITIONS)
        sentence = asks.sentence(text, RECORD, None, DEFINITIONS, ("Reply:", evidence.marked(reply, i)))
        out += [
            {"question": "status", "key": key, "request": status.payload()},
            {"question": "sentence", "key": key, "request": sentence.payload()},
        ]
    return out


def drawn_item(task: str, old_sub: int, reply: str = REPLY, position: int = 7, text: str | None = None):
    """An item as it was drawn under the older view: its request, its label, and its key row with the older index."""
    text = OLD[old_sub] if text is None else text
    if task == "status":
        request = asks.status(evidence.status_view(reply, text), OLDER)
    else:
        request = asks.sentence(text, RECORD, None, OLDER)
    item = {"id": f"{task}-{old_sub}-{position}", "task": task, "request": request.payload(), "expected": "x"}
    row = {"id": item["id"], "task": task, "key": ["b", 1, position, old_sub]}
    return item, row


def said(request: dict) -> str:
    """The sentence a status or sentence request judges: its "Sentence:" line, read here on its own."""
    return request["user"].split("Judge the sentence", 1)[0].rsplit("\nSentence: ", 1)[1].split("\n", 1)[0]


def test_a_shifted_sentence_is_rebuilt_onto_the_same_sentence_at_heads_index_for_status_and_sentence():
    assert evidence.sentences(REPLY) == ["1. The date is set.", "It holds.", "Thanks."]  # head's view: one fewer
    for task in ("status", "sentence"):
        item, row = drawn_item(task, 2)  # "It holds.": index 2 under the older view, 1 under head's
        rebuilt, missing = sampler.reassemble([item], [row], captured_reply())
        assert missing == {}, task
        (found,) = rebuilt
        assert said(found["request"]) == "It holds.", task  # never "Thanks.", head's index 2
        assert (found["id"], found["task"], found["expected"]) == (item["id"], task, "x")
        spaced, _ = drawn_item(task, 2, text="It  holds. ")  # the text, whitespace-normalised, is the join
        assert said(sampler.reassemble([spaced], [row], captured_reply())[0][0]["request"]) == "It holds.", task


def test_a_unit_head_no_longer_has_is_gone_and_one_it_has_twice_is_ambiguous():
    marker, _ = drawn_item("status", 0)  # "1." alone: head joins it to the next sentence
    joined, _ = drawn_item("sentence", 1)  # "The date is set.": head's is "1. The date is set."
    twice = "Thanks. Thanks."
    repeated, repeated_row = drawn_item("status", 0, reply=twice, position=9, text="Thanks.")
    rows = [
        {"id": marker["id"], "task": "status", "key": ["b", 1, 7, 0]},
        {"id": joined["id"], "task": "sentence", "key": ["b", 1, 7, 1]},
        repeated_row,
    ]
    head = captured_reply() + captured_reply(twice, position=9)
    rebuilt, missing = sampler.reassemble([marker, joined, repeated], rows, head)
    assert rebuilt == [] and missing == {"gone": [marker["id"], joined["id"]], "ambiguous": [repeated["id"]]}


def test_dropping_the_unmatched_is_an_explicit_act_and_drops_only_those():
    kept, kept_row = drawn_item("status", 2)
    gone, gone_row = drawn_item("status", 0)
    head = captured_reply()
    assert sampler.reassemble([kept, gone], [kept_row, gone_row], head)[0] == []  # refused by default
    rebuilt, missing = sampler.reassemble([kept, gone], [kept_row, gone_row], head, drop_unmatched=True)
    assert [i["id"] for i in rebuilt] == [kept["id"]] and missing == {"gone": [gone["id"]]}
    unknown = dict(kept, id="unknown")
    assert sampler.reassemble([kept, unknown], [kept_row], head, drop_unmatched=True) == (
        [],
        {"no key row": ["unknown"]},
    )  # a data error is never dropped


def test_a_support_or_simulator_item_keeps_its_key_and_its_unit_is_checked_too():
    view = "c1 (x is the item), established: i\n[doc o] i is the one."
    key = {"batch": "b", "run": 1, "position": 4, "sub": 0}
    head = [{"question": "support", "key": key, "request": asks.support(view, DEFINITIONS).payload()}]
    row = {"id": "s1", "task": "support", "key": ["b", 1, 4, 0]}
    same = {"id": "s1", "task": "support", "request": asks.support(view, OLDER).payload(), "expected": "supported"}
    rebuilt, missing = sampler.reassemble([same], [row], head)
    assert missing == {} and rebuilt[0]["request"] == head[0]["request"]
    other = dict(same, request=asks.support("c1 (x is the item), established: j\n[doc o] j.", OLDER).payload())
    assert sampler.reassemble([other], [row], head) == ([], {"gone": ["s1"]})  # its key, but another claim
    moved = dict(row, key=["b", 1, 4, 1])  # a key no view shifts, and head has none there: a data error
    assert sampler.reassemble([same], [moved], head, drop_unmatched=True) == ([], {"not captured": ["s1"]})
    message = "…\n\n# What the member was given to answer\nbrief\n\nMember's message: d is p."
    head = [{"question": "simulator", "key": key, "request": asks.simulator(message, DEFINITIONS).payload()}]
    item = {"id": "m1", "task": "simulator", "request": asks.simulator(message, OLDER).payload(), "expected": "x"}
    assert sampler.reassemble([item], [dict(row, id="m1", task="simulator")], head)[1] == {}
    assert sampler.judged_unit("simulator", head[0]["request"]["user"]) == "d is p."


def test_no_splitter_moves_a_support_or_simulator_key_and_another_splitter_moves_the_status_and_sentence_ones(
    tmp_path, monkeypatch
):
    from test_capture import a_batch, placed

    from workflow_kernel.evaluation.capture import capture

    batch, pack = a_batch(tmp_path)
    where = placed(tmp_path, batch)
    head = capture(batch, pack, None, **where)["requests"]

    def spans(text: str) -> list[tuple[int, int]]:  # another splitter: it cuts at every word
        return [(m.start(), m.end()) for m in re.finditer(r"\S+", text)]

    monkeypatch.setattr(evidence, "sentence_spans", spans)
    monkeypatch.setattr(evidence, "sentences", lambda text: [text[a:b] for a, b in spans(text)])
    other = capture(batch, pack, None, **where)["requests"]

    def at(entries, tasks):
        return {json.dumps(e["key"], sort_keys=True): e["request"] for e in entries if e["question"] in tasks}

    assert {e["question"] for e in head} >= {"support", "simulator", "status", "sentence"}
    fixed = at(head, ("support", "simulator"))
    assert fixed and at(other, ("support", "simulator")) == fixed  # keyed by journal and sidecar positions alone
    units = {k: said(r) for k, r in at(head, sampler.SHIFTING).items()}
    moved = {k: said(r) for k, r in at(other, sampler.SHIFTING).items()}
    assert units.keys() <= moved.keys() and any(moved[k] != unit for k, unit in units.items())  # now other units


def test_the_command_refuses_the_unmatched_by_reason_and_task_and_drops_them_only_when_asked(
    tmp_path, monkeypatch, capsys
):
    from placeholder_pack import index_over
    from test_capture import a_batch, placed
    from test_sentence_view import drawn

    import workflow_kernel.evaluation.capture as captures
    from workflow_kernel.evaluation.__main__ import main

    batch, pack = a_batch(tmp_path / "a")
    where = placed(tmp_path, batch)
    original = captures.capture
    monkeypatch.setattr(captures, "capture", lambda b, p, r=None: original(b, p, r, **where))
    export, rows = drawn(captures.capture(batch, pack)["requests"])
    gone = next(e for e in export if e["task"] == "status")
    unit = sampler.judged_unit("status", gone["request"]["user"])
    elsewhere = gone["request"]["user"].replace(f"\nSentence: {unit}\n", "\nSentence: Not in this reply.\n")
    labels = {"support": "supported", "status": "states", "simulator": "within_brief"}
    items = [{**e, "expected": labels[e["task"]]} for e in export]
    items[export.index(gone)]["request"] = {**gone["request"], "user": elsewhere}
    path, keys, out = tmp_path / "items.jsonl", tmp_path / "keys.jsonl", tmp_path / "rebuilt.jsonl"
    path.write_text("".join(json.dumps(i) + "\n" for i in items))
    keys.write_text("".join(json.dumps(row) + "\n" for row in rows))
    common = ["reassemble", "--items", str(path), "--keys", str(keys), "--batch", str(batch)]
    common += ["--pack", str(index_over(Path(pack.root).parent)), "--set", str(pack.root), "--out", str(out)]
    assert main(common) == 1 and not out.exists()
    refusal = json.loads(capsys.readouterr().out)
    assert refusal["counts"] == {"gone": {"status": 1}} and refusal["missing"] == {"gone": [gone["id"]]}
    assert "--drop-unmatched" in refusal["refused"] and refusal["to"] is None
    assert main([*common, "--drop-unmatched"]) == 0
    summary = json.loads(capsys.readouterr().out)
    written = out.read_text()
    assert [json.loads(line)["id"] for line in written.splitlines()] == [
        i["id"] for i in items if i["id"] != gone["id"]
    ]
    assert summary["counts"] == {"rebuilt": {"support": 2, "status": 1, "simulator": 1}, "gone": {"status": 1}}
    assert summary["dropped"] == {"gone": [gone["id"]]} and gone["id"] not in written
    assert summary["from"] == refusal["from"] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert summary["to"] == hashlib.sha256(written.encode()).hexdigest()


#: A pack's guidance as a real pack writes it: each text begins with its task's first label, as the core's does, so
#: an assembled request holds that label twice.
LABELLED = {
    "status": "states: the pack's reading of states. does_not_state: the pack's reading of the rest.",
    "sentence": "supported: the pack's reading of supported. unsupported: the pack's reading of the rest.",
    "support": "supported: the pack's reading of supported. unsupported: the pack's reading of the rest.",
    "simulator": "within_brief: the pack's reading of within_brief. beyond_content: the pack's reading of the rest.",
}


def test_items_drawn_under_one_definition_block_keep_their_units_under_an_assembled_instrument(tmp_path, monkeypatch):
    import placeholder_pack
    from test_capture import a_batch, placed

    from workflow_kernel.evaluation.capture import capture
    from workflow_kernel.packs import pack as packs

    batch, pack = a_batch(tmp_path / "a")
    where = placed(tmp_path, batch)
    tasks = ("support", "status", "sentence", "simulator")
    drawn_under = [e for e in capture(batch, pack, None, **where)["requests"] if e["question"] in tasks]  # the core
    monkeypatch.setattr(placeholder_pack, "GUIDANCE", LABELLED)
    index, problems = packs.load_index(placeholder_pack.index_over(Path(pack.root).parent))
    assembled, problems = packs.load(pack.root, index=index)
    assert assembled is not None, problems
    head = capture(batch, assembled, None, **where)["requests"]  # the core, the precedence, then the pack's guidance

    def blocks(entry: dict) -> int:  # the definition blocks a request holds: its task's first label, as a word
        label = LABELLED[entry["question"]].split(" ", 1)[0]
        return len(re.findall(rf"(?<![\w]){re.escape(label)} ", entry["request"]["user"]))

    assert {e["question"] for e in drawn_under} == set(tasks)
    assert {blocks(e) for e in drawn_under} == {1}
    assert {blocks(e) for e in head if e["question"] in tasks} == {2}
    fixed = ("batch", "run", "position", "sub")
    items = [
        {"id": f"i{n}", "task": e["question"], "request": e["request"], "expected": "x"}
        for n, e in enumerate(drawn_under)
    ]
    rows = [
        {
            "id": f"i{n}",
            "task": e["question"],
            "key": [e["key"][k] for k in fixed],
            "extra": {k: v for k, v in e["key"].items() if k not in fixed},
        }
        for n, e in enumerate(drawn_under)
    ]
    rebuilt, missing = sampler.reassemble(items, rows, head)
    assert missing == {}  # every task, simulator included: none gone
    at = {(e["question"], json.dumps(e["key"], sort_keys=True)): e["request"] for e in head}
    for e, item, done in zip(drawn_under, items, rebuilt, strict=True):
        assert done["id"] == item["id"] and done["request"] == at[(e["question"], json.dumps(e["key"], sort_keys=True))]
        unit = sampler.judged_unit(item["task"], item["request"]["user"])
        assert unit and sampler.judged_unit(item["task"], done["request"]["user"]) == unit, item["task"]
