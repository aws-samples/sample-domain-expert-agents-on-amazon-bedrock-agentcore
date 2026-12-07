"""§3 Static semantics: validation reports every violation at once, each with its path, and a method that violates
any rule does not run.

`syntax` checks rule 1 and the placement parts of rules 4 and 8. This module checks the rules that relate keys to one
another (2, 3, 5, 6 and 7), and an installation's bindings (rule 9).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from .folders import Folder
from .ports import Target
from .syntax import Attribute, Expectation, Method, Ref, Stage, Violation, as_folder, index, join, parse


@dataclass(frozen=True)
class Validation:
    """The outcome of validating one method. `method` is set only when there are no violations."""

    method: Method | None
    violations: tuple[Violation, ...]


@dataclass(frozen=True)
class Binding:
    """An installation's binding of a `system` name to a callable target (§3, rule 9)."""

    system: str
    target: Target


def validate(folder: Path | Folder, uses: Mapping[str, Method] | None = None) -> Validation:
    """Validate the method in `folder`. `uses` supplies the validated methods its `uses` names."""
    tree, violations = parse(as_folder(folder))
    if tree is None:
        return Validation(None, tuple(violations))
    checker = _Checker(tree, dict(uses or {}), violations)
    checker.run()
    if violations:
        return Validation(None, tuple(violations))
    return Validation(tree, ())


def check_bindings(methods: Iterable[Method], bindings: Sequence[Binding]) -> tuple[Violation, ...]:
    """Rule 9: every `system` name is bound to exactly one target, and every operation it names exists there."""
    targets: dict[str, list[Target]] = defaultdict(list)
    for binding in bindings:
        targets[binding.system].append(binding.target)
    violations = []
    for method in methods:
        for integration in method.integrations:
            if integration.system is None:
                continue
            path = join("integrations", integration.name)
            bound = targets.get(integration.system, [])
            if len(bound) != 1:
                violations.append(
                    Violation(
                        9,
                        join(path, "system"),
                        f"system {integration.system!r} is bound to {len(bound)} "
                        f"targets in method {method.name!r}; it must be bound to exactly one",
                    )
                )
                continue
            offered = bound[0].operations()
            for key, operations in (("read", integration.read), ("act", integration.act)):
                for i, operation in enumerate(operations):
                    if operation not in offered:
                        violations.append(
                            Violation(
                                9,
                                index(join(path, key), i),
                                f"operation {operation!r} does not exist at the "
                                f"target bound to {integration.system!r} (method {method.name!r})",
                            )
                        )
    return tuple(violations)


class _Checker:
    def __init__(self, method: Method, library: dict[str, Method], violations: list[Violation]):
        self.m = method
        self.library = library
        self.violations = violations
        self.roles = set(method.role_names) | {"user"}

    def err(self, rule: int, path: str, message: str, file: str = "method.yaml") -> None:
        self.violations.append(Violation(rule, path, message, file))

    def run(self) -> None:
        self.rule_2_names()
        self.rule_3_order()
        self.rule_5_integrations()
        for stage in self.m.stages:
            for e in stage.establish:
                path = join(join(join("stages", stage.name), "establish"), e.name)
                self.rule_6_members(e, path)
                if e.for_each is not None:
                    self.rule_7_for_each(stage, e, path)
                for a in e.record or ():
                    self.rule_6_members(a, join(join(path, "record"), a.name))

    # rule 2: names resolve

    def rule_2_names(self) -> None:
        m = self.m
        if "user" in m.role_names:
            self.err(2, "roles.user", "user always exists and is never declared")
        for i, name in enumerate(m.uses):
            if name not in self.library:
                self.err(2, index("uses", i), f"used method {name!r} is not available")
        stage_names = {s.name for s in m.stages}
        integration_names = {i.name for i in m.integrations}
        for stage in m.stages:
            path = join("stages", stage.name)
            if stage.confirm not in self.roles:
                self.err(2, join(path, "confirm"), f"role {stage.confirm!r} is not declared")
            for i, after in enumerate(stage.after):
                if after not in stage_names:
                    self.err(2, index(join(path, "after"), i), f"stage {after!r} does not exist")
            for i, name in enumerate(stage.integrations):
                if name not in integration_names:
                    self.err(2, index(join(path, "integrations"), i), f"integration {name!r} does not exist")
            for e in stage.establish:
                epath = join(join(path, "establish"), e.name)
                for value, vpath in [(e, epath)] + [(a, join(join(epath, "record"), a.name)) for a in e.record or ()]:
                    if value.by is not None and value.by not in self.roles:
                        self.err(2, join(vpath, "by"), f"role {value.by!r} is not declared")
                    if value.item_of is not None and value.item_of.integration not in integration_names:
                        self.err(2, join(vpath, "item_of"), f"integration {value.item_of.integration!r} does not exist")

    def resolve(self, ref: Ref, path: str) -> tuple[Method, Stage, Expectation] | None:
        """The expectation a ref names, or None after reporting why it does not resolve (rule 2)."""
        if ref.method is not None:
            if ref.method not in self.m.uses:
                self.err(2, path, f"{ref.method!r} is not a used method; a prefixed ref names a method in uses")
                return None
            if ref.method not in self.library:
                self.err(2, path, f"used method {ref.method!r} is not available")
                return None
            method = self.library[ref.method]
        else:
            method = self.m
        stage = method.stage(ref.stage)
        expectation = stage.expectation(ref.expectation) if stage else None
        if stage is None or expectation is None:
            self.err(2, path, f"{ref} names no declared expectation")
            return None
        return method, stage, expectation

    # rule 3: sound order

    def rule_3_order(self) -> None:
        stages = {s.name: s for s in self.m.stages}
        if not any(not s.after for s in self.m.stages):
            self.err(3, "stages", "at least one stage has no after")
        edges = {name: [a for a in s.after if a in stages] for name, s in stages.items()}
        for name in _on_cycles(edges):
            self.err(3, join(join("stages", name), "after"), "after is acyclic")

    # rule 5: integrations

    def rule_5_integrations(self) -> None:
        for i in self.m.integrations:
            path = join("integrations", i.name)
            if "system" not in i.keys:
                self.err(5, path, "an integration names its system")
            if "read" not in i.keys and "act" not in i.keys:
                self.err(5, path, "an integration needs at least one of read or act")
            if "act" in i.keys and "approve" not in i.keys:
                self.err(5, join(path, "approve"), "approve is required with act")
            if "approve" in i.keys:
                if "act" not in i.keys:
                    self.err(1, join(path, "approve"), "approve appears only in an integration with act")
                elif i.approve is not None and i.approve not in self.roles:
                    self.err(5, join(path, "approve"), f"approve is an existing role; {i.approve!r} does not exist")

    # rule 6: members

    def rule_6_members(self, value: Attribute, path: str) -> None:
        """item_of names a system integration of its method with at least one read operation."""
        item_of = value.item_of
        if item_of is None:
            return
        integration = self.m.integration(item_of.integration)
        if integration is None:
            return  # reported under rule 2
        if not integration.read:
            self.err(
                6,
                join(path, "item_of"),
                f"{integration.name!r} has no read operation; item_of names a system integration with at least one",
            )

    # rule 7: contract tier

    def rule_7_for_each(self, stage: Stage, e: Expectation, path: str) -> None:
        fpath = join(path, "for_each")
        assert e.for_each is not None  # called only for an expectation with for_each
        resolved = self.resolve(e.for_each, fpath)
        if resolved is None:
            return
        method, target_stage, target = resolved
        if target.type != "list":
            self.err(7, fpath, f"a for_each target is a list; {e.for_each} is {target.type}")
        if method is self.m and target_stage.name not in self._transitive_after(stage.name):
            self.err(7, fpath, f"the stage of {e.for_each} is not in the transitive after of {stage.name!r}")

    def _transitive_after(self, name: str) -> set[str]:
        seen: set[str] = set()
        start = self.m.stage(name)
        assert start is not None  # the stage being checked
        todo = list(start.after)
        while todo:
            current = todo.pop()
            reached = self.m.stage(current)
            if current in seen or reached is None:
                continue
            seen.add(current)
            todo.extend(reached.after)
        return seen


def _on_cycles(edges: dict[str, list[str]]) -> list[str]:
    """The nodes that lie on a cycle (Tarjan's strongly connected components), in the order of `edges`."""
    index_of: dict[str, int] = {}
    low: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    cyclic: set[str] = set()
    counter = [0]

    def visit(v: str) -> None:
        index_of[v] = low[v] = counter[0]
        counter[0] += 1
        stack.append(v)
        on_stack.add(v)
        for w in edges[v]:
            if w not in index_of:
                visit(w)
                low[v] = min(low[v], low[w])
            elif w in on_stack:
                low[v] = min(low[v], index_of[w])
        if low[v] == index_of[v]:
            component = []
            while True:
                w = stack.pop()
                on_stack.discard(w)
                component.append(w)
                if w == v:
                    break
            if len(component) > 1 or v in edges[v]:
                cyclic.update(component)

    for v in edges:
        if v not in index_of:
            visit(v)
    return [v for v in edges if v in cyclic]
