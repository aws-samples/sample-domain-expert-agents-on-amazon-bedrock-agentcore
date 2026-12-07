"""The demo's documents, rendered for a day (demo/render.py): the same day gives the same bytes; another day gives the
same documents with only their dates moved; the set holds them as rendered for its reference day; and the delivery
note gives a dispatch date and no roast date."""

import datetime as dt
import re

from new_beans_case import DAYS, SET, render

DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def test_the_same_day_renders_the_same_bytes():
    assert render.render(DAYS[1]) == render.render(DAYS[1])


def test_another_day_moves_only_the_dates():
    one, other = render.render(DAYS[0]), render.render(DAYS[1])
    assert set(one) == set(other) == set(render.DOCUMENTS)
    assert {n: DATE.sub("DATE", t) for n, t in one.items()} == {n: DATE.sub("DATE", t) for n, t in other.items()}
    assert one != other


def test_the_dates_sit_before_the_day_rendered_for():
    day = dt.date(2026, 7, 18)
    documents = render.render(day)
    assert DATE.findall(documents["bag-label.md"]) == ["2026-07-13"]
    assert DATE.findall(documents["delivery-note.md"]) == ["2026-07-17"]
    assert not DATE.search(documents["spec-sheet.md"]) and not DATE.search(documents["house-standard.md"])


def test_the_delivery_note_gives_a_dispatch_date_and_no_roast_date():
    note = render.render(DAYS[0])["delivery-note.md"]
    assert "Dispatched on: 2026-03-01" in note and DATE.findall(note) == ["2026-03-01"]
    assert not re.search(r"roasted|roast date", note, re.IGNORECASE)


def test_the_sets_documents_are_those_rendered_for_its_reference_day():
    held = {p.name: p.read_text(encoding="utf-8") for p in (SET / "documents").iterdir()}
    assert held == render.render(render.REFERENCE)


def test_the_command_writes_the_documents_for_the_day_it_is_given(tmp_path, capsys):
    assert render.main(["--out", str(tmp_path), "--today", "2026-07-18"]) == 0
    assert {p.name: p.read_text(encoding="utf-8") for p in tmp_path.iterdir()} == render.render(dt.date(2026, 7, 18))
    assert "for 2026-07-18" in capsys.readouterr().out
