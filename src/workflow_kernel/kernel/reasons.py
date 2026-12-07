"""Refusal reasons with a code: kernel support for the evaluation's dev-evidence rates (docs/evaluation/framework.md
§9), with no behaviour change.

A coded reason is a `str`: its text is exactly the text the reason always had, and every text operation on it (the
tool result the agent reads joins the reasons) yields that plain text. The code rides along only as an attribute,
which the runner's sidecar records beside the reasons. It is never shown to the agent, never journaled, and it is no
part of the specification's language. A reason without a code is a plain `str`.
"""

from __future__ import annotations

#: The codes, and what each marks.
CODES = {
    "shape": "E4: an action's arguments do not fit its form",
    "handle": "a reason that names a handle that does not exist: no such claim, question, message, recorded result, "
    "document or version, or no such declared stage, expectation or record attribute",
    "request": "E4's act check: a per-operation tool's request does not fit its target's published input schema",
    "pointer": "G1: a pointer does not resolve",
    "wrapped": "G4: a value sent as a list for an expectation that is not a list",
}


class Reason(str):
    """A refusal reason's text, with its code."""

    code: str

    def __new__(cls, code: str, text: str) -> Reason:
        if code not in CODES:
            raise ValueError(f"no reason code {code!r}")
        made = super().__new__(cls, text)
        made.code = code
        return made

    def __getnewargs__(self) -> tuple[str, str]:  # type: ignore[override]  # copy and pickle rebuild it with its code
        return (self.code, str(self))


def coded(code: str, text: str) -> Reason:
    """The reason `text`, unchanged, carrying `code`."""
    return Reason(code, text)


def code_of(reason: str) -> str | None:
    return getattr(reason, "code", None)
