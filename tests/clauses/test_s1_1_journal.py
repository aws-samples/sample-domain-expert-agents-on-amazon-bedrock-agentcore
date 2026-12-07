"""§1.1 Journal: the append-only, hash-chained log of every event. The case's state is a function of its journal."""

import json
import unicodedata

import pytest
from helpers import Recorder, opened_case

from workflow_kernel.adapters.files import FileStore
from workflow_kernel.kernel.case import fold
from workflow_kernel.kernel.journal import GENESIS, Journal, _hash, canonical, verify

clause = pytest.mark.clause


@clause("§1.1 journal")
def test_each_event_is_chained_to_its_predecessor():
    r = opened_case()
    events = r.journal.events()
    assert events[0].prev == GENESIS
    assert all(e.prev == p.hash for p, e in zip(events, events[1:]))
    assert [e.seq for e in events] == list(range(1, len(events) + 1))
    assert verify(r.store.lines()) == ()


@clause("§1.1 journal")
def test_the_genesis_event_names_the_canonical_form():
    r = opened_case()
    assert r.journal.events()[0].canon == "1"
    assert all(e.canon is None for e in r.journal.events()[1:])
    lines = list(r.store.lines())
    genesis = json.loads(lines[0])
    del genesis["canon"]
    assert verify([canonical(genesis)] + lines[1:])


@clause("§1.1 journal")
def test_an_altered_event_breaks_the_chain():
    r = opened_case()
    lines = list(r.store.lines())
    event = json.loads(lines[2])
    event["data"]["member"] = "u9"
    lines[2] = canonical(event)
    problems = verify(lines)
    assert problems and problems[0].seq == 3


@clause("§1.1 journal")
def test_an_altered_event_with_a_recomputed_hash_breaks_the_link_to_its_successor():
    lines = list(opened_case().store.lines())
    event = json.loads(lines[2])
    event["data"]["member"] = "u9"
    event["hash"] = _hash(event)
    lines[2] = canonical(event)
    assert [p.seq for p in verify(lines)] == [4]


@clause("§1.1 journal")
def test_a_removed_or_reordered_event_breaks_the_chain():
    lines = list(opened_case().store.lines())
    assert verify(lines[:1] + lines[2:])
    assert verify([lines[0], lines[2], lines[1], lines[3]])


@clause("§1.1 journal")
def test_the_journal_is_append_only_and_reopening_continues_the_chain():
    r = opened_case()
    reopened = Journal(r.store)
    event = reopened.append("message.posted", "2026-11-24T11:00:00Z", {"message": "q1", "member": "u2", "text": "…"})
    assert event.seq == 5 and event.prev == r.journal.events()[-1].hash
    assert verify(r.store.lines()) == ()
    assert not hasattr(reopened, "update") and not hasattr(reopened, "delete")


@clause("§1.1 journal")
def test_serialization_is_canonical():
    assert canonical({"b": "1", "a": ["x", {"d": "2", "c": None}]}) == canonical(
        {"a": ["x", {"c": None, "d": "2"}], "b": "1"}
    )
    composed, decomposed = "é", unicodedata.normalize("NFD", "é")
    assert composed != decomposed and canonical({"t": composed}) == canonical({"t": decomposed})
    assert b" " not in canonical({"a": ["1", "2"]})
    for bad in ({"x": 1.5}, {"x": True}, {1: "x"}):
        with pytest.raises(TypeError):
            canonical(bad)


@clause("§1.1 journal")
def test_a_stored_journal_reads_back_byte_for_byte(tmp_path):
    store = FileStore(tmp_path / "case")
    r = Recorder(store)
    r.add("case.opened", admin="u1")
    r.add("message.posted", message="q1", member="u1", text="naïve…")
    reread = FileStore(tmp_path / "case")
    assert list(reread.lines()) == [canonical(e.record()) for e in r.journal.events()]
    assert verify(reread.lines()) == ()


@clause("§1.1 journal")
def test_the_case_state_is_a_function_of_its_journal(tmp_path):
    store = FileStore(tmp_path / "case")
    r = Recorder(store)
    for kind, data in [(e.kind, e.data) for e in opened_case().journal.events()]:
        r.add(kind, **data)
    first = fold(r.journal.events()).snapshot()
    again = fold(Journal(FileStore(tmp_path / "case")).events()).snapshot()
    assert first == again
