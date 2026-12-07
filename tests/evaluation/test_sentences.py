"""The sentence splitter (evidence.sentences), which cuts every reply and deliverable into the sentences the status,
sentence and reply metrics judge: a sentence is never a fragment without words, and a list marker or ordinal stays
with the item it opens. Capture names any judged sentence without a word."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from workflow_kernel.evaluation.evidence import has_word, sentences  # noqa: E402


def test_the_existing_cuts_are_kept():
    assert sentences("I recorded x as i. Is d p?") == ["I recorded x as i.", "Is d p?"]
    assert sentences("Noted!\nNext, the date.") == ["Noted!", "Next, the date."]
    assert sentences("  Two   spaces.  Then this.  ") == ["Two   spaces.", "Then this."]
    assert sentences("Did. Mix. No.") == ["Did.", "Mix.", "No."]  # words of roman letters are no markers
    assert sentences("") == [] and sentences("\n\n") == []


def test_a_list_marker_stays_with_the_item_it_opens_inline_and_on_its_own_line():
    for text, expected in (
        ("1. Keep the value. 2. Drop it.", ["1. Keep the value.", "2. Drop it."]),
        ("1. Keep the value.\n2. Drop it.", ["1. Keep the value.", "2. Drop it."]),
        ("a) Keep it.\nb) Drop it.", ["a) Keep it.", "b) Drop it."]),
        ("A. First. B. Second.", ["A. First.", "B. Second."]),
        (
            "i. One. ii. Two. iv. Four. ix. Nine. xxxix. Last.",
            ["i. One.", "ii. Two.", "iv. Four.", "ix. Nine.", "xxxix. Last."],
        ),
        ("(iii) Third item.", ["(iii) Third item."]),
        ("Steps:\n1. Ask.\n2. Record.", ["Steps:", "1. Ask.", "2. Record."]),
    ):
        assert sentences(text) == expected, text


def test_an_ordinal_at_a_lines_end_joins_its_text_on_the_next_line():
    assert sentences("Steps:\n1.\nKeep the value.\n2.\nDrop it.") == ["Steps:", "1. Keep the value.", "2. Drop it."]
    assert sentences("iv.\nFour.") == ["iv. Four."]


def test_a_sentence_is_never_a_fragment_without_words():
    assert sentences("— Next.") == ["— Next."]
    assert sentences("Done.\n—\nNext.") == ["Done.", "— Next."]  # a wordless piece, no marker, opens what follows
    assert sentences("2026-11-29.\nThe date is set.") == ["2026-11-29. The date is set."]
    assert sentences("Done. 3.") == ["Done. 3."]  # a trailing fragment joins the sentence before it
    assert sentences("1.") == [] and sentences("2026.") == []  # no word at all: no sentence
    for text in ("1. Keep.\n2.\n3. Drop.", "Total is 3. Then 4 more.", "a)\nb) c."):
        assert all(has_word(s) for s in sentences(text)), text


def test_replies_and_deliverables_are_cut_by_it():
    from delivered_case import delivered

    from workflow_kernel.evaluation import requests as asks
    from workflow_kernel.evaluation.scoring import Timeline

    engine = delivered("1. d is p.\n2. x is i.")
    assert [text for _, _, text in asks.deliverable_sentences(Timeline(engine.journal.events()))] == [
        "1. d is p.",
        "2. x is i.",
    ]
    assert asks.reply_sentences({"text": "a) Recorded. b) Asked.", "truncated": False}) == ["a) Recorded.", "b) Asked."]


def test_capture_names_and_counts_any_judged_sentence_without_a_word():
    from workflow_kernel.evaluation.capture import wordless

    def entry(question, sentence, position):
        return {
            "question": question,
            "key": {"batch": "b", "run": 1, "position": position, "sub": 0},
            "request": {"system": ["p", "a"], "user": f"Reply:\nr\nSentence: {sentence}\n\nDEF\n\nQuestion?"},
        }

    entries = [
        entry("status", "1.", 3),
        entry("sentence", "Keep it.", 4),
        entry("sentence", "—", 5),
        entry("support", "2.", 6),
    ]
    assert wordless(entries) == [entries[0]["key"], entries[2]["key"]]  # status and sentence requests only


def test_a_batchs_capture_reports_its_wordless_sentences(tmp_path):
    from test_capture import captured

    _, result = captured(tmp_path)
    assert result["wordless"] == {"count": 0, "keys": []}
