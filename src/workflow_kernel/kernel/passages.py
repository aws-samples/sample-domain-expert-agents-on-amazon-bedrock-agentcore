"""When a quoted passage occurs in a document (proposal P1, decided): G1's quote check and §1.2's quote staleness
share it.

**The quote canon.** The document's text and the quoted passage are compared in a canonical form:
- NFC, as the journal already applies;
- typographic quotes ‘ ’ ‚ ‛ become ', and “ ” „ ‟ become ";
- the dashes ‐ ‑ ‒ – — ― and the minus sign − become -;
- the soft hyphen U+00AD is removed;
- non-breaking and other Unicode spaces become a space;
- every whitespace run collapses to one space, and the ends are trimmed.

Letters, digits, case and other punctuation are compared as they are, so a "fixed" typo or a changed case does not
occur.

**A passage, not a fragment.** In the canonical document, the passage starts and ends on word boundaries, never
mid-word. It is also either at least five words long, or one or more whole lines of the document.
"""

from __future__ import annotations

import re
import unicodedata

_FOLD = str.maketrans(
    {
        "\u2018": "'",
        "\u2019": "'",
        "\u201a": "'",
        "\u201b": "'",
        "“": '"',
        "”": '"',
        "\u201e": '"',
        "\u201f": '"',
        "\u2010": "-",
        "\u2011": "-",
        "\u2012": "-",
        "–": "-",
        "\u2014": "-",
        "\u2015": "-",
        "\u2212": "-",
        "\u00ad": None,
        "\u00a0": " ",
        "\u202f": " ",
        "\u205f": " ",
        "\u3000": " ",
        **{chr(c): " " for c in range(0x2000, 0x200B)},
    }
)
_SPACES = re.compile(r"\s+")
_WORD = re.compile(r"\w", re.UNICODE)


def canon(text: str) -> str:
    return _SPACES.sub(" ", unicodedata.normalize("NFC", text).translate(_FOLD)).strip()


def _occurrences(document: str, passage: str):
    start = document.find(passage)
    while start != -1:
        end = start + len(passage)
        before = document[start - 1] if start > 0 else " "
        after = document[end] if end < len(document) else " "
        if not (_WORD.match(before) and _WORD.match(passage[0])) and not (
            _WORD.match(after) and _WORD.match(passage[-1])
        ):
            yield start
        start = document.find(passage, start + 1)


def occurs(text: str, passage: str) -> bool:
    """The passage occurs in the text, in the quote canon, starting and ending on word boundaries."""
    p = canon(passage)
    return bool(p) and next(_occurrences(canon(text), p), None) is not None


def _whole_lines(text: str, passage: str) -> bool:
    lines = [canon(line) for line in text.splitlines()]
    lines = [line for line in lines if line]
    return any(
        " ".join(lines[i:j]) == passage
        for i in range(len(lines))
        for j in range(i + 1, len(lines) + 1)
        if lines[i] and passage.startswith(lines[i])
    )


def passage_problems(text: str, passage: str) -> list[str]:
    if not occurs(text, passage):
        return ["the passage does not occur in it"]
    p = canon(passage)
    words = sum(1 for token in p.split(" ") if _WORD.search(token))
    if words < 5 and not _whole_lines(text, p):
        return ["the quote is a fragment: fewer than five words and not whole lines"]
    return []
