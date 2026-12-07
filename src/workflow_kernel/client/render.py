"""What the terminal shows is made safe here (docs/architecture/host.md, 7): every control character of relayed text
escaped; and what still awaits a member's answer, as the events have it: a presented stage, a held call."""

from __future__ import annotations

import json
import unicodedata
from dataclasses import dataclass, field

#: Formatting characters that reorder text on screen (bidirectional overrides and isolates): escaped like controls.
BIDI = set("\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069")


def safe(text: str) -> str:
    """Text from the host (replies, messages, names, reasons) made inert for a terminal: every control character but
    newline and tab, and every bidirectional override, is shown escaped, so nothing relayed can drive the screen."""
    out = []
    for ch in text:
        if ch in "\n\t" or (unicodedata.category(ch) != "Cc" and ch not in BIDI):
            out.append(ch)
        else:
            out.append(f"\\x{ord(ch):02x}" if ord(ch) < 0x100 else f"\\u{ord(ch):04x}")
    return "".join(out)


def shown(value) -> str:
    """A relayed value as inert text: a string as it is, anything else as JSON, control characters escaped."""
    return safe(value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, sort_keys=True))


@dataclass
class Awaiting:
    """What awaits a member's answer, as the events have it: stages presented and not yet answered, calls held and not
    yet answered (each with its held event's data: the exact request an approval lets through). The host decides who
    may answer; the terminal only shows what is open."""

    stages: dict[str, int] = field(default_factory=dict)
    calls: dict[str, dict] = field(default_factory=dict)

    def take(self, event: dict) -> None:
        kind, d = event.get("kind"), event.get("data") or {}
        if kind == "stage.presented":
            self.stages[str(d.get("stage"))] = int(event.get("seq", 0))
        elif kind in ("stage.confirmed", "stage.declined"):
            self.stages.pop(str(d.get("stage")), None)
        elif kind == "call.held":
            self.calls[str(d.get("call"))] = dict(d)
        elif kind in ("call.approved", "call.refused"):
            self.calls.pop(str(d.get("call")), None)
