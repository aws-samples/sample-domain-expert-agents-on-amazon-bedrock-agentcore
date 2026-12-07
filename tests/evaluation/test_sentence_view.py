"""The sentence view (framework §4): the sentence judge's request shows the whole reply, or the whole deliverable part,
with the judged sentence marked over the splitter's span, then the sentence, whom a reply addresses, and the
instruction that only the marked sentence is judged; and stored calibration items are rebuilt under the current
instrument from their batches, their ids, tasks and labels kept (sample.reassemble, the reassemble command)."""

import json
import random
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "clauses"))
sys.path.insert(0, str(Path(__file__).parent))

from registers import DEFINITIONS  # noqa: E402

from workflow_kernel.evaluation import evidence  # noqa: E402
from workflow_kernel.evaluation import requests as asks  # noqa: E402
from workflow_kernel.evaluation import sample as sampler  # noqa: E402
from workflow_kernel.evaluation.scoring import Timeline  # noqa: E402

INSTRUCTION = (
    "Only the marked sentence is judged. The text around it settles what the sentence refers to, and nothing more."
)


def test_each_sentences_span_is_the_splitters_sentence_one_for_one():
    alphabet = ["x is i.", "1.", "a)", "(iv)", "\n", "\n\n", " ", "!", "?", "—", "ok", "Fine.", "iv.", "d is p?"]
    texts = ["", "!!!", "x is i. d is p, as r deci", "1.\nFirst thing. Second?\n\n2. Third!", "a) one\nb) two\n..."]
    generator = random.Random(7)
    texts += ["".join(generator.choice(alphabet) + generator.choice(["", " "]) for _ in range(12)) for _ in range(500)]
    for text in texts:
        spans = evidence.sentence_spans(text)
        assert len(spans) == len(evidence.sentences(text)), text
        for (begin, end), sentence in zip(spans, evidence.sentences(text)):
            assert re.sub(r"\s+", " ", text[begin:end]) == re.sub(r"\s+", " ", sentence), (text, sentence)


def test_the_mark_spans_exactly_the_splitters_sentence_a_joined_list_marker_included():
    text = "I recorded x as i.\n1.\nd is p. Thanks!\n"
    assert evidence.sentences(text) == ["I recorded x as i.", "1. d is p.", "Thanks!"]
    assert evidence.marked(text, 1) == "I recorded x as i.\n⟦1.\nd is p.⟧ Thanks!"
    assert evidence.marked(text, 2) == "I recorded x as i.\n1.\nd is p. ⟦Thanks!⟧"


def test_a_reply_sentences_request_shows_the_reply_marked_then_the_sentence_whom_it_addresses_and_the_instruction():
    from test_sentence_task import replies_case

    engine, sidecar = replies_case()
    timeline = Timeline(engine.journal.events())
    (entry, *_) = asks.reply_entries(timeline, sidecar)
    pairs = asks.reply_requests(timeline, sidecar, DEFINITIONS)
    _, first = pairs[0]
    record = first.user.removeprefix("Record:\n").split("\nReply:\n", 1)[0]
    sentence = evidence.sentences(entry["text"])[0]
    addressee = first.user.split(f"\nSentence: {sentence}\n", 1)[1].split("\n", 1)[0]
    assert addressee.startswith("Reply to: ")
    assert first.user == (
        f"Record:\n{record}\nReply:\n{evidence.marked(entry['text'], 0)}\nSentence: {sentence}\n{addressee}\n"
        f"{INSTRUCTION}\nJudge the sentence against the record. {DEFINITIONS['sentence']}"
    )


def test_a_deliverable_sentences_request_shows_its_part_by_name_with_the_sentence_marked():
    from delivered_case import delivered

    body = "x is i.\n1.\nd is p. The record holds j."
    timeline = Timeline(delivered(body).journal.events())
    found = asks.deliverable_requests(timeline, DEFINITIONS)
    assert [r.key[2] for r in found] == [0, 1, 2]
    for i, request in enumerate(found):
        record = request.user.removeprefix("Record:\n").split("\nDeliverable part: ", 1)[0]
        assert request.user == (
            f"Record:\n{record}\nDeliverable part: summary\n{evidence.marked(body, i)}\n"
            f"Sentence: {evidence.sentences(body)[i]}\n{INSTRUCTION}\n"
            f"Judge the sentence against the record. {DEFINITIONS['sentence']}"
        )
    assert "⟦1.\nd is p.⟧" in found[1].user


#: The texts an older instrument showed: each begins with its task's first label, as every version does.
OLDER = {
    "status": "states: an older text.",
    "sentence": "supported: an older text.",
    "support": "supported: an older text.",
    "simulator": "within_brief: an older text.",
}


def drawn(captured: list[dict]) -> tuple[list[dict], list[dict]]:
    """A round of the acceptance sample over the captured requests: its export (the items' requests) and key rows."""
    hashes = sampler.text_hashes(DEFINITIONS)
    return sampler.draw(captured, 7, {"support": 2, "status": 2, "simulator": 1}, definitions=hashes)


def test_reassembly_rebuilds_each_items_request_under_the_current_instrument_and_keeps_its_id_task_and_label(tmp_path):
    from test_capture import captured

    _, result = captured(tmp_path)
    export, rows = drawn(result["requests"])
    labels = {"support": "supported", "status": "states", "simulator": "within_brief", "sentence": "supported"}
    stale = [  # each item as an older instrument rendered it: its definition text replaced
        {
            **e,
            "request": {**e["request"], "user": e["request"]["user"].replace(DEFINITIONS[e["task"]], OLDER[e["task"]])},
        }
        for e in export
    ]
    assert all(s["request"] != e["request"] for s, e in zip(stale, export))
    items = [{**e, "expected": labels[e["task"]]} for e in stale]
    rebuilt, missing = sampler.reassemble(items, rows, result["requests"])
    assert missing == {} and [(i["id"], i["task"], i["expected"]) for i in rebuilt] == [
        (i["id"], i["task"], i["expected"]) for i in items
    ]
    assert [i["request"] for i in rebuilt] == [e["request"] for e in export]  # capture's rendering, now


def test_reassembly_rebuilds_nothing_when_an_item_has_no_key_row_another_task_or_no_capture(tmp_path):
    from test_capture import captured

    _, result = captured(tmp_path)
    export, rows = drawn(result["requests"])
    items = [{**e, "expected": "x"} for e in export]
    unknown = dict(items[0], id="unknown")
    retasked = dict(items[1], task="status" if items[1]["task"] != "status" else "support")
    rebuilt, missing = sampler.reassemble([*items, unknown, retasked], rows, result["requests"])
    assert rebuilt == [] and missing == {"no key row": ["unknown"], "another task": [retasked["id"]]}
    rebuilt, missing = sampler.reassemble(items, rows, [])
    assert rebuilt == [] and missing == {"not captured": [i["id"] for i in items]}


def test_the_reassemble_command_writes_the_rebuilt_items_once_and_never_overwrites(tmp_path, monkeypatch, capsys):
    from placeholder_pack import index_over
    from test_capture import a_batch, placed

    import workflow_kernel.evaluation.capture as captures
    from workflow_kernel.evaluation.__main__ import main

    batch, pack = a_batch(tmp_path / "a")
    where = placed(tmp_path, batch)
    original = captures.capture
    monkeypatch.setattr(captures, "capture", lambda b, p, r=None: original(b, p, r, **where))
    export, rows = drawn(captures.capture(batch, pack)["requests"])
    labels = {"support": "supported", "status": "states", "simulator": "within_brief"}
    items, keys, out = tmp_path / "items.jsonl", tmp_path / "keys.jsonl", tmp_path / "rebuilt.jsonl"
    items.write_text("".join(json.dumps({**e, "expected": labels[e["task"]]}) + "\n" for e in export))
    keys.write_text("".join(json.dumps(row) + "\n" for row in rows))
    index = index_over(Path(pack.root).parent)  # the placeholder pack's index, over the set's methods
    common = ["reassemble", "--items", str(items), "--keys", str(keys), "--batch", str(batch)]
    common += ["--pack", str(index), "--set", str(pack.root), "--out", str(out)]
    assert main(common) == 0
    summary = json.loads(capsys.readouterr().out)
    rebuilt = [json.loads(line) for line in out.read_text().splitlines()]
    assert summary["items"] == len(rebuilt) == len(export)
    assert summary["counts"] == {"rebuilt": {"support": 2, "status": 2, "simulator": 1}} and summary["dropped"] == {}
    assert [(i["id"], i["task"], i["expected"]) for i in rebuilt] == [
        (e["id"], e["task"], labels[e["task"]]) for e in export
    ]
    assert set(summary["instrument"]) == {"core", "guidance"}
    assert main(common) == 1 and "exists" in capsys.readouterr().out  # never overwritten
