"""Render the demo's documents for a day: python demo/render.py --out DIR [--today YYYY-MM-DD].

The case's dates live in two documents only, the bag label (the day the lot was roasted) and the delivery note (the
day it was dispatched), so that the demo runs on any day: each is written relative to the day it is rendered for. The
lot was roasted five days before that day, and dispatched the day before. The other two documents carry no date and
are copied as they are. The set's own documents are these, rendered for its reference day (REFERENCE).

Standard library only. The day defaults to today only on the command line; `render` itself takes the day it is given.
"""

from __future__ import annotations

import argparse
import datetime as dt
import sys
from pathlib import Path

TEMPLATES = Path(__file__).resolve().parent / "templates"
#: The day the set's own documents are rendered for: a Monday.
REFERENCE = dt.date(2026, 3, 2)
#: Each dated document's fields, as days before the day rendered for.
OFFSETS = {"roasted": 5, "dispatched": 1}
DOCUMENTS = ("bag-label.md", "delivery-note.md", "spec-sheet.md", "house-standard.md")


def render(day: dt.date) -> dict[str, str]:
    """Each document's text for `day`, by file name."""
    values = {name: (day - dt.timedelta(days=before)).isoformat() for name, before in OFFSETS.items()}
    out = {}
    for name in DOCUMENTS:
        text = (TEMPLATES / name).read_text(encoding="utf-8")
        for field, value in values.items():
            text = text.replace("{{" + field + "}}", value)
        out[name] = text
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="render", description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", type=Path, required=True, help="the folder to write the documents to")
    parser.add_argument("--today", type=dt.date.fromisoformat, default=None, help="the day, YYYY-MM-DD (today)")
    args = parser.parse_args(argv)
    day = args.today or dt.date.today()
    args.out.mkdir(parents=True, exist_ok=True)
    for name, text in render(day).items():
        (args.out / name).write_text(text, encoding="utf-8")
    print(f"rendered {len(DOCUMENTS)} documents for {day.isoformat()} in {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
