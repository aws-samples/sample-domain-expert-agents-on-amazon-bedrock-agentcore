"""The event cursor (client/events.py, docs/architecture/host.md 7): N in memory, duplicates dropped, a gap a fault."""

import pytest

from workflow_kernel.client.events import EventCursor, EventGap


def events(*seqs):
    return [{"seq": s, "kind": "k", "data": {}} for s in seqs]


def test_the_cursor_takes_each_event_after_n_once_in_order():
    cursor = EventCursor()
    assert cursor.request() == {"act": "events", "since": 0}
    assert [e["seq"] for e in cursor.take(events(2, 1, 3))] == [1, 2, 3]
    assert cursor.since == 3 and cursor.request() == {"act": "events", "since": 3}
    assert [e["seq"] for e in cursor.take(events(2, 3, 4, 4))] == [4]  # duplicates by seq are dropped
    assert cursor.take([]) == [] and cursor.since == 4


def test_a_gap_is_a_fault_never_skipped_and_the_cursor_does_not_move():
    cursor = EventCursor(since=3)
    with pytest.raises(EventGap) as gap:
        cursor.take(events(5, 6))
    assert (gap.value.expected, gap.value.found) == (4, 5) and cursor.since == 3
    with pytest.raises(EventGap):
        cursor.take(events(4, 6))  # a hole inside the batch too
    assert cursor.since == 3
    with pytest.raises(ValueError):
        EventCursor(since=-1)
