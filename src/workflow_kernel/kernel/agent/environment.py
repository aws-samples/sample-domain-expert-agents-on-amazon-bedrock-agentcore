"""The environment variables that break LangChain or send the agent's requests away, refused at start (host design 6:
configuration is validated before the host serves)."""

from __future__ import annotations

import os
from collections.abc import Mapping

#: Each makes every LangChain call fail (LangChain's tracer v1 is gone).
FAILING = ("LANGCHAIN_TRACING", "LANGCHAIN_HANDLER")
#: Each would send the agent's requests, case text included, to LangSmith; tracing is off (host design 4).
TRACING = ("LANGSMITH_TRACING", "LANGSMITH_TRACING_V2", "LANGCHAIN_TRACING_V2")


def refused(environ: Mapping[str, str] | None = None) -> list[str]:
    """Why the agent must not start in this environment, one reason per variable; empty when it may."""
    environ = os.environ if environ is None else environ
    out = [f"{name} is set: it makes every LangChain call fail; unset it" for name in FAILING if environ.get(name)]
    out += [
        f"{name} is set: it would send the agent's requests to LangSmith, and tracing is off; unset it"
        for name in TRACING
        if str(environ.get(name, "")).lower() == "true"
    ]
    return out
