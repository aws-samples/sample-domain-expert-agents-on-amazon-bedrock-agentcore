"""E4's actions, their argument schemas, and the check of arguments against those same schemas.

The tool schemas the agent sees and the shapes the engine accepts are one definition, so they cannot disagree
(schema–engine parity): an argument the schema excludes is refused locally with its expected shape as the reason,
and nothing the engine accepts is excluded by the schema. Every typed field maps to a term the specification already
fixes: the §1.1 evidence kinds, the §2.4 value types (and a record expectation's list of keys), refs and claim ids,
and the method's declared deliver parts. Nothing is coerced: a JSON-encoded string, a number where a decimal string
is required, or any other mismatch is refused, never parsed, cast or defaulted.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from collections.abc import Iterable
from typing import Any

from .reasons import coded

STRING = {"type": "string"}
INTEGER = {"type": "integer"}
STRINGS = {"type": "array", "items": STRING}


def _object(properties: dict, required: list[str]) -> dict:
    return {"type": "object", "properties": properties, "required": required, "additionalProperties": False}


#: §1.1's evidence kinds: a member's message, a quote, a pointer into a recorded result, another claim (at the revision
#: cited).
EVIDENCE = {
    "oneOf": [
        _object({"message": STRING}, ["message"]),
        _object(
            {
                "quote": _object(
                    {"document": STRING, "version": INTEGER, "passage": STRING}, ["document", "version", "passage"]
                )
            },
            ["quote"],
        ),
        _object({"pointer": _object({"result": STRING, "path": STRINGS}, ["result", "path"])}, ["pointer"]),
        _object({"claim": _object({"id": STRING, "revision": INTEGER}, ["id", "revision"])}, ["claim"]),
    ]
}

#: A question is about refs of its stage's expectations, or ids of its claims (§1.1).
ABOUT = {"oneOf": [_object({"expectation": STRING}, ["expectation"]), _object({"claim": STRING}, ["claim"])]}

#: §2.4's values: text, number (its decimal string), date and yes/no are strings; a list, and a record expectation's
#: list of record keys, are arrays of strings; an absent claim has none.
VALUE = {
    "type": ["string", "array", "null"],
    "items": STRING,
    "description": "text, number, date and yes/no take ONE string, never an array (a one-element array such "
    'as ["x"] is refused): text a string; number its decimal string, e.g. "6" (never a JSON '
    'number); date "YYYY-MM-DD"; yes/no "yes" or "no". Only list takes an array of '
    "strings, and so does a record expectation (the array of its record keys). absent: no value",
}

STATES = ("established", "recommended", "assumed", "absent")


def schemas(case=None) -> dict[str, dict]:
    """Every action's argument schema. deliver's parts are the declared part names of the joined methods."""
    parts = sorted({part for joined in (case.methods if case else ()) for part, _ in joined.method.deliver})
    return _fresh(
        {
            "establish": _object(
                {
                    "expectation": STRING,
                    "record": STRING,
                    "attribute": STRING,
                    "claim": STRING,
                    "description": STRING,
                    "kind": {"type": "string", "enum": ["fact", "judgement", "decision"]},
                    "type": {"type": "string", "enum": ["text", "number", "date", "yes/no", "list"]},
                    "state": {"type": "string", "enum": list(STATES)},
                    "value": VALUE,
                    "reading": {"type": "string", "enum": ["none", "unknown"]},
                    "reasons": STRING,
                    "change_reason": STRING,
                    "evidence": {"type": "array", "items": EVIDENCE},
                },
                ["state", "evidence"],
            ),
            "retract": _object({"claim": STRING, "reason": STRING}, ["claim", "reason"]),
            "ask": _object(
                {"owner": STRING, "about": {"type": "array", "items": ABOUT}, "text": STRING},
                ["owner", "about", "text"],
            ),
            "propose": _object(
                {"question": STRING, "answer": STRING, "basis": {"type": "array", "items": EVIDENCE}},
                ["question", "answer", "basis"],
            ),
            "read": _object({"document": STRING, "version": INTEGER, "message": STRING, "result": STRING}, []),
            "complete": _object({}, []),
            "focus": _object({"stage": STRING}, ["stage"]),
            "deliver": _object({"method": STRING, "parts": _object({p: STRING for p in parts}, [])}, ["parts"]),
            **{name: operation.schema for name, operation in operations(case).items()},
        }
    )


def _fresh(value):
    """A copy with no shared sub-objects, so that describing one field never describes another."""
    return json.loads(json.dumps(value))


NAMES = ("establish", "retract", "ask", "propose", "read", "complete", "focus", "deliver")


class Operation:
    """A declared operation of a system integration, as its own native tool (E4's call, one tool per operation):
    its arguments are the request, typed by the input schema its target publishes, or any JSON object
    when it publishes none."""

    def __init__(
        self,
        method: str,
        integration: str,
        operation: str,
        kind: str,
        approve: str | None,
        contract: dict | None,
        name: str,
    ):
        self.method, self.integration, self.operation, self.kind, self.approve = (
            method,
            integration,
            operation,
            kind,
            approve,
        )
        self.name = name
        self.contract = contract or {}
        published = self.contract.get("input")
        self.schema = (
            _fresh(published)
            if isinstance(published, dict) and published.get("type") == "object"
            else {"type": "object"}
        )
        self.checked = isinstance(published, dict)


def operations(case=None) -> dict[str, Operation]:
    """Every declared operation of the joined methods, with the contract recorded for its target: constant per case
    (it changes only when a method joins), whatever the active stage. E5 scopes the calls."""
    declared = []
    for joined in case.methods if case else ():
        for integration in joined.method.integrations:
            if integration.system is None:
                continue
            for kind, names in (("read", integration.read), ("act", integration.act)):
                declared += [(joined.name, integration, kind, name) for name in names]
    names = tool_names((method, integration.name, name) for method, integration, _, name in declared)
    found: dict[str, Operation] = {}
    for method, integration, kind, name in declared:
        tool = names[(method, integration.name, name)]
        found[tool] = Operation(
            method,
            integration.name,
            name,
            kind,
            integration.approve if kind == "act" else None,
            case.contract(integration.system).get(name),
            tool,
        )
    return found


#: Converse's tool names (docs/development/engineering-notes.md): this alphabet, at most 64 characters, unique per request.
TOOL_NAME = re.compile(r"[a-zA-Z0-9_-]{1,64}\Z")
LIMIT = 64


def tool_names(declared: Iterable[tuple[str, str, str]]) -> dict[tuple[str, str, str], str]:
    """Each (method, integration, operation) its tool name, valid and unique by construction, never a reason to
    refuse a join: <method>__<integration>__<operation> when that is unique and fits; otherwise a stable shortened
    name with a hash of the full dotted name (which the tool's description carries). It depends only on the set of
    operations, never their order."""
    triples = sorted(set(declared))
    full = {t: "__".join(t) for t in triples}
    counts = Counter(full.values())
    names = {t: n for t, n in full.items() if counts[n] == 1 and TOOL_NAME.match(n)}
    used = set(names.values()) | set(NAMES)
    for t in triples:
        if t in names:
            continue
        digest = hashlib.sha256(".".join(t).encode("utf-8")).hexdigest()
        stem = re.sub(r"[^a-zA-Z0-9_-]", "_", full[t])
        width = 8
        name = f"{stem[: LIMIT - width - 1]}_{digest[:width]}"
        while name in used and width < len(digest) - 1:
            width += 4
            name = f"{stem[: LIMIT - width - 1]}_{digest[:width]}"
        names[t] = name
        used.add(name)
    return names


_TYPES: dict[str, type | tuple[type, ...]] = {
    "string": str,
    "integer": int,
    "number": (int, float),
    "array": list,
    "object": dict,
    "null": type(None),
}

#: The JSON Schema keywords the check asserts, and those that only annotate. A published input schema that uses any
#: other keyword cannot be checked as written, so a request against it is refused rather than passed unchecked
#: (a misfit is refused, never repaired).
ASSERTED = {
    "type",
    "enum",
    "const",
    "properties",
    "required",
    "additionalProperties",
    "items",
    "oneOf",
    "anyOf",
    "allOf",
    "minLength",
    "maxLength",
    "pattern",
    "minItems",
    "maxItems",
    "minimum",
    "maximum",
}
ANNOTATIONS = {
    "description",
    "title",
    "format",
    "examples",
    "default",
    "$schema",
    "$id",
    "$comment",
    "readOnly",
    "writeOnly",
    "deprecated",
    "contentMediaType",
    "contentEncoding",
}


def unchecked(schema: Any) -> list[str]:
    """The keywords of a schema (at any depth) that the check does not assert and that are no annotation."""
    if not isinstance(schema, dict):
        return []
    found = sorted(set(schema) - ASSERTED - ANNOTATIONS)
    for key in ("properties",):
        for sub in (schema.get(key) or {}).values():
            found += unchecked(sub)
    for key in ("items", "additionalProperties"):
        found += unchecked(schema.get(key))
    for key in ("oneOf", "anyOf", "allOf"):
        for sub in schema.get(key) or []:
            found += unchecked(sub)
    return sorted(set(found))


def problems(action: str, args: Any, case=None) -> list[str]:
    """The ways `args` does not fit `action`'s schema, each naming the expected shape (E4)."""
    schema = schemas(case).get(action)
    if schema is None:
        known = [*NAMES, *operations(case)]
        return [coded("shape", f"E4: there is no action {action!r}; the actions are {', '.join(known)}")]
    operation = operations(case).get(action)
    if operation is not None:
        published = operation.contract.get("input")
        if isinstance(published, dict):  # the request is checked against the published input schema
            beyond = unchecked(published)
            if beyond:
                return [
                    f"E4: {action}: its target's published input schema uses {', '.join(beyond)}, which the "
                    f"engine cannot check, so no request is passed unchecked"
                ]
            schema = published
        return [coded("request", f"E4: {action}: {p}") for p in check(args, schema, "request")]
    return [coded("shape", f"E4: {action}: {p}") for p in check(args, schema, "arguments")]


def check(value: Any, schema: dict, where: str) -> list[str]:
    if not isinstance(schema, dict):
        return [] if schema is not False else [f"{where} is excluded"]
    if "oneOf" in schema:
        fits = [s for s in schema["oneOf"] if not check(value, s, where)]
        if len(fits) != 1:
            return [f"{where} is exactly one of: {'; '.join(shape(s) for s in schema['oneOf'])}"]
    if "anyOf" in schema and not any(not check(value, s, where) for s in schema["anyOf"]):
        return [f"{where} is any of: {'; '.join(shape(s) for s in schema['anyOf'])}"]
    out = [p for s in schema.get("allOf", []) for p in check(value, s, where)]
    kinds = schema.get("type")
    if kinds is not None:
        allowed = kinds if isinstance(kinds, list) else [kinds]
        fitting = (
            ("boolean" in allowed)
            if isinstance(value, bool)
            else any(isinstance(value, _TYPES[k]) for k in allowed if k in _TYPES)
        )
        if not fitting:
            return out + [f"{where} is {shape(schema)}, not {_name(value)}"]
    if "enum" in schema and value not in schema["enum"]:
        named = (v if isinstance(v, str) else json.dumps(v) for v in schema["enum"])
        out.append(f"{where} is one of {', '.join(named)}")
    if "const" in schema and value != schema["const"]:
        out.append(f"{where} is {json.dumps(schema['const'])}")
    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            out.append(f"{where} has at least {schema['minLength']} characters")
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            out.append(f"{where} has at most {schema['maxLength']} characters")
        if "pattern" in schema:
            try:
                if re.search(schema["pattern"], value) is None:
                    out.append(f"{where} matches {schema['pattern']}")
            except re.error:
                out.append(f"{where}: the pattern {schema['pattern']} cannot be checked")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            out.append(f"{where} is at least {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            out.append(f"{where} is at most {schema['maximum']}")
    if isinstance(value, dict):
        for name in schema.get("required", []):
            if name not in value:
                out.append(f"{where} needs {name}")
        properties = schema.get("properties", {})
        extra = schema.get("additionalProperties", True)
        for name, item in value.items():
            if name in properties:
                out += check(item, properties[name], f"{where}.{name}")
            elif extra is False:
                out.append(f"{where} takes no {name!r}")
            elif isinstance(extra, dict):
                out += check(item, extra, f"{where}.{name}")
    if isinstance(value, list):
        if "items" in schema:
            for i, item in enumerate(value):
                out += check(item, schema["items"], f"{where}[{i}]")
        if "minItems" in schema and len(value) < schema["minItems"]:
            out.append(f"{where} has at least {schema['minItems']} items")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            out.append(f"{where} has at most {schema['maxItems']} items")
    return out


def shape(schema: dict) -> str:
    """A schema in words, for a refusal's reason."""
    if "oneOf" in schema:
        return " or ".join(shape(s) for s in schema["oneOf"])
    kinds = schema.get("type")
    if isinstance(kinds, list):
        return " or ".join(shape({**schema, "type": k}) for k in kinds)
    if kinds == "object" and "properties" in schema:
        fields = ", ".join(f"{k}: {shape(v)}" for k, v in schema["properties"].items())
        return "{" + fields + "}"
    if kinds == "object":
        return "a JSON object"
    if kinds == "array":
        return f"a list of {shape(schema.get('items', {}))}" if "items" in schema else "a list"
    if kinds == "string":
        return "a string" + (f" ({'/'.join(schema['enum'])})" if "enum" in schema else "")
    if kinds == "integer":
        return "an integer"
    if kinds == "null":
        return "null"
    return "a value"


def _name(value: Any) -> str:
    if isinstance(value, bool):
        return "a boolean"
    if isinstance(value, str):
        return "a string"
    if isinstance(value, (int, float)):
        return "a number"
    if isinstance(value, list):
        return "a list"
    if isinstance(value, dict):
        return "an object"
    return "null" if value is None else type(value).__name__
