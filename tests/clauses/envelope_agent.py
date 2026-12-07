"""A scripted agent that knows nothing but the envelope: every argument it passes is parsed from the rendered text of
the request it is given. No address, ref, id or shape is hard-coded. A presentation defect therefore breaks it.

It is a test double for the model port, generic over methods: it handles decisions (asking their role, or recording a
member's answer), item_of values (a member of what the named integration holds: it outlines the material, gets the
collection, and cites the member's element of `keys`; for a record attribute, the collection under the record's
item), records under for_each, a system's read and act operations (each its own tool, named in the active stage, with
the arguments its published input requires), a discovered fact (established, then retracted), reads of a document, a
listed message and a recorded result, completion, focus and delivery.
"""

from __future__ import annotations

import json
import re

from workflow_kernel.kernel.conversation import ModelReply, ToolCall


class Seen:
    def __init__(self, request):
        self.system = "\n".join(request.system)
        self.state = request.messages[0].text
        self.results = [r.content for m in request.messages[1:] for r in m.results]
        self.text = self.system + "\n" + self.state

    def active(self):
        m = re.search(r"^active stage (\S+)$", self.system, re.M)
        return m.group(1) if m else None

    def progress(self):
        return re.findall(r"^  (\w+\.\w+): (\w+)", self.state.split("progress:")[1].split("claims of")[0], re.M)

    def expectations(self):
        out = []
        for ref, kind, rest in re.findall(r"^  (\w+\.\w+\.\w+): (fact|judgement|decision) (.*)$", self.system, re.M):
            out.append({"ref": ref, "kind": kind, "constraints": rest})
        return out

    def attributes(self, ref):
        out, capture = [], False
        for line in self.system.splitlines():
            if line.startswith(f"  {ref}: "):
                capture = True
                continue
            if capture:
                m = re.match(r"    attribute (\w+): (fact|judgement|decision) (.*)", line)
                if not m:
                    break
                out.append(m.groups())
        return out

    def listed_results(self):
        """The recorded results the state lists: (id, integration.operation, request)."""
        body = self.state.split("recorded integration results:")[1].split("calls held for approval:")[0]
        return [
            (rid, op, json.loads(request))
            for rid, op, request in re.findall(r"^  (\S+): (\S+) (\{.*?\})(?: \(failed: .*\))?$", body, re.M)
        ]

    def responses(self):
        """The responses this turn's tool results carry: {result id: response}."""
        out = {}
        for content in self.results:
            if content.startswith("ok: "):
                value = json.loads(content[4:])
                if isinstance(value, dict) and "result" in value and "response" in value:
                    out[value["result"]] = value["response"]
        return out

    def tool(self, method, integration, operation):
        m = re.search(
            rf"^  operation {method}\.{integration}\.{operation} \((?:read|act); tool (\S+)\)$", self.system, re.M
        )
        return m.group(1) if m else None

    def required_arguments(self, tool):
        """Arguments for each field the operation's published input requires: an empty list or string."""
        lines = self.system.splitlines()
        start = next((i for i, line in enumerate(lines) if line.endswith(f"; tool {tool})")), None)
        for line in lines[start + 1 :] if start is not None else []:
            if line.startswith("  operation "):
                break
            if line.startswith("    input: "):
                schema = json.loads(line[len("    input: ") :])
                return {
                    name: [] if schema["properties"][name].get("type") == "array" else ""
                    for name in schema.get("required", [])
                }
        return {}

    def claims_of_active(self):
        part = self.state.split("claims of the active stage", 1)
        body = part[1].split("citable claims of the case:")[0] if len(part) > 1 else ""
        return re.findall(r"^  (\S+) revision (\d+) (.*)$", body, re.M)

    def citable(self):
        body = self.state.split("citable claims of the case:")[1].split("open questions:")[0]
        return {
            cid: (int(rev), json.loads(value))
            for cid, rev, value in re.findall(r"^  (\S+) revision (\d+) = (.+?) \(", body, re.M)
        }

    def message(self):
        m = re.search(r"^message (\S+) from (\S+): (.*)$", self.state, re.M)
        return m.groups() if m else None

    def speaker_roles(self):
        m = re.search(r"^speaking: \S+ \((.*)\)$", self.state, re.M)
        return [r.strip() for r in m.group(1).split(",")] if m else []

    def questions(self):
        body = self.state.split("open questions:")[1].split("documents:")[0]
        return re.findall(r"^  (\S+) in (\S+), owner (\S+), about (\S+), ", body, re.M)

    def documents(self):
        body = self.state.split("documents:")[1].split("messages:")[0]
        return re.findall(r"^  (\S+) version (\d+)", body, re.M)

    def listed_messages(self):
        body = self.state.split("messages:")[1].split("recorded integration results:")[0]
        return re.findall(r"^  (\S+) by (\S+) at ", body, re.M)

    def recorded(self):
        body = self.state.split("recorded integration results:")[1].split("calls held for approval:")[0]
        return re.findall(r"^  (\S+): ", body, re.M)

    def operations(self):
        """The active stage's operations, each with its kind and the tool that calls it."""
        return re.findall(r"^  operation (\S+) \((read|act); tool (\S+)\)$", self.system, re.M)

    def deliver_parts(self):
        method = re.search(r"^method (\w+)$", self.system, re.M).group(1)
        return method, re.findall(r"^deliver (\w+): ", self.system, re.M)


class EnvelopeAgent:
    def __init__(self):
        self.calls = []
        self.read_forms: set[str] = set()
        self.done: set[str] = set()

    def step(self, request):
        seen = Seen(request)
        call = self.decide(seen)
        if call is None:
            return ModelReply(text="waiting")
        name, args = call
        self.calls.append(name)
        if name == "read":
            self.read_forms.add(next(k for k in ("document", "knowledge", "message", "result") if k in args))
        return ModelReply(calls=(ToolCall(f"t{len(self.calls)}", name, args),))

    def once(self, key):
        if key in self.done:
            return False
        self.done.add(key)
        return True

    def decide(self, seen: Seen):
        stage = seen.active()
        progress = dict(seen.progress())
        if stage is None:
            if progress and all(state == "done" for state in progress.values()):
                method, parts = seen.deliver_parts()
                if self.once("deliver"):
                    return "deliver", {"method": method, "parts": {p: f"The {p} of the work." for p in parts}}
                return None
            for ref, state in seen.progress():
                if state == "open":
                    return "focus", {"stage": ref}
            return None
        message = seen.message()
        claimed = {cid for cid, _, _ in seen.claims_of_active()}
        citable = seen.citable()
        for doc, version in seen.documents():
            if self.once(f"read {doc}"):
                return "read", {"document": doc, "version": int(version)}
        for listed, author in seen.listed_messages():
            if author != "agent" and listed != (message or ("",))[0] and self.once("read a message"):
                return "read", {"message": listed}
        if message and self.once(f"note {stage}"):
            return "establish", {
                "description": "a note",
                "kind": "fact",
                "type": "text",
                "state": "established",
                "value": message[2],
                "evidence": [{"message": message[0]}],
            }
        for cid, _rev, rest in seen.claims_of_active():
            if "discovered fact" in rest and "a note" in rest and self.once(f"retract {cid}"):
                return "retract", {"claim": cid, "reason": "only a note"}
        for qid, _qstage, owner, _about in seen.questions():
            if message and owner in seen.speaker_roles() and self.once(f"propose {qid}"):
                return "propose", {"question": qid, "answer": message[2], "basis": [{"message": message[0]}]}
        if message is None:
            return None
        method = stage.split(".")[0]
        for e in seen.expectations():
            ref, rest = e["ref"], e["constraints"]
            if ref in claimed:
                continue
            if e["kind"] == "decision":
                role = re.search(r"by (\w+)", rest).group(1)
                option = re.search(r"options ([\w, ]+?)[;)]", rest).group(1).split(", ")[0]
                if message and role in seen.speaker_roles():
                    return "establish", {
                        "expectation": ref,
                        "state": "established",
                        "value": option,
                        "evidence": [{"message": message[0]}],
                    }
                if not seen.questions() and self.once(f"ask {ref}"):
                    return "ask", {"owner": role, "about": [{"expectation": ref}], "text": f"What is {ref}?"}
                continue
            item_of = re.search(r"item_of (\w+):", rest)
            for_each = re.search(r"for_each (\S+?)[;)]", rest)
            if for_each:
                source = ".".join(ref.split(".")[:1] + for_each.group(1).split("."))
                keys = citable.get(source, (0, []))[1]
                for key in keys:
                    for attribute, _kind, arest in seen.attributes(ref):
                        cid = f"{ref}[{key}].{attribute}"
                        if cid in claimed:
                            continue
                        nested = re.search(r"item_of (\w+):", arest)
                        if not nested:
                            return "establish", {
                                "expectation": ref,
                                "record": key,
                                "attribute": attribute,
                                "state": "established",
                                "value": message[2],
                                "reasons": "…",
                                "evidence": [{"message": message[0]}],
                            }
                        step, found = self.member(seen, method, nested.group(1), within=key)
                        if step is not None:
                            return step
                        value, evidence = found
                        return "establish", {
                            "expectation": ref,
                            "record": key,
                            "attribute": attribute,
                            "state": "established",
                            "value": value,
                            "reasons": "a member",
                            "evidence": [evidence, {"message": message[0]}],
                        }
                return "establish", {
                    "expectation": ref,
                    "state": "established",
                    "value": keys,
                    "reasons": "one record per item",
                    "evidence": [{"message": message[0]}],
                }
            if item_of:
                step, found = self.member(seen, method, item_of.group(1))
                if step is not None:
                    return step
                first, evidence = found
                value = [first] if "type list" in rest else first
                return "establish", {
                    "expectation": ref,
                    "state": "established",
                    "value": value,
                    "reasons": "a member",
                    "evidence": [evidence, {"message": message[0]}],
                }
        for _, _, tool in seen.operations():
            if self.once(f"call {stage} {tool}"):
                return tool, seen.required_arguments(tool)
        for result in seen.recorded():
            if self.once(f"read {result}"):
                return "read", {"result": result}
        if self.once(f"complete {stage} {len(claimed)}"):
            return "complete", {}
        return None

    def member(self, seen: Seen, method: str, integration: str, within: str | None = None):
        """The next step toward a member of what `integration` holds, or (None, (member, its keys pointer)): outline
        the material, read the outline, get the collection (for a record attribute, the shallowest one under the
        record's item), and cite the first element of its keys."""
        listed = seen.listed_results()
        outlines = [rid for rid, op, request in listed if op == f"{integration}.outline"]
        if not outlines:
            return (seen.tool(method, integration, "outline"), {"path": []}), None
        shape = seen.responses().get(outlines[0], {}).get("outline")
        if shape is None:
            return ("read", {"result": outlines[0]}), None
        path = _collection(shape, within)
        gets = [rid for rid, op, request in listed if op == f"{integration}.get" and request == {"path": path}]
        if not gets:
            return (seen.tool(method, integration, "get"), {"path": path}), None
        node = shape
        for step in path:
            node = node[step]
        return None, (next(iter(node)), {"pointer": {"result": gets[0], "path": ["keys", "[0]"]}})


def _collection(shape: dict, within: str | None) -> list[str]:
    """The shallowest collection (a non-empty map of maps) in an outline, passing through `within` when given."""
    frontier = [([], shape)]
    while frontier:
        path, node = frontier.pop(0)
        if (
            isinstance(node, dict)
            and node
            and all(isinstance(v, dict) for v in node.values())
            and path
            and (within is None or within in path[:-1])
        ):
            return path
        if isinstance(node, dict):
            frontier += [([*path, key], value) for key, value in node.items()]
    raise LookupError("no collection in the outline")
