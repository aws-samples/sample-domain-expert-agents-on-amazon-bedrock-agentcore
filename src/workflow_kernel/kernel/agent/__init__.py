"""The agent's turn on LangChain (docs/architecture/components.md, decision 6): `create_agent` drives one turn's model
calls and tool calls; the kernel's envelope, engine and rules reach it through the documented runtime context,
middleware and callbacks. The kernel's domain (case, guards, engine, journal, envelope) is untouched: this package is
where LangChain calls into it, and the only part of the kernel that imports LangChain (tools/check_imports.py)."""
