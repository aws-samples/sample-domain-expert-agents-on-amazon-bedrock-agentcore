"""The import contract: the kernel imports neither the evaluation, the adapters, the host nor the packs; the adapters
import neither the evaluation, the host nor the packs; the packs (a pack's loader and its fixtures' binding, one path
for the host and the evaluation alike) import only the kernel and the adapters; and the host does not import the
evaluation (the evaluation runner calls the host's act loop, never the other way round). The client reaches a host only through a transport, so it imports none of
the kernel, the adapters, the host or the evaluation, and no other module of the package imports the client. The
client's screen library (rich, in the `client` extra alone) is imported by the client alone, so nothing the host image
holds needs it. No module of the package imports anything from tools/, whose scripts (the local launcher and the platform model among them)
are never part of the package or its image. LangChain's agent stack (langchain, langchain_core, langgraph, langsmith) is imported
only by the kernel's agent package (workflow_kernel.kernel.agent) and the Bedrock chat adapter
(workflow_kernel.adapters.bedrock_chat), and LangChain's AWS integration (langchain_aws) by that adapter alone, so that
nothing else of the package depends on a framework or a provider through it.

Every import in every module is read from its syntax tree, a lazy one inside a function included, and resolved to the
absolute module it names (a relative one against its package). A dynamic import by string (importlib, __import__) is a
violation too wherever it appears in the kernel, the adapters, the packs or the host, since it cannot be checked.

Run: python tools/check_imports.py [SRC]. It prints each violation as path:line: importer -> imported, and exits 1 if
any.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

ROOT = "workflow_kernel"

#: Each package, with the packages it may not import.
FORBIDDEN = {
    f"{ROOT}.kernel": (f"{ROOT}.evaluation", f"{ROOT}.adapters", f"{ROOT}.host", f"{ROOT}.packs"),
    f"{ROOT}.adapters": (f"{ROOT}.evaluation", f"{ROOT}.host", f"{ROOT}.packs"),
    f"{ROOT}.packs": (f"{ROOT}.evaluation", f"{ROOT}.host"),
    f"{ROOT}.host": (f"{ROOT}.evaluation",),
    f"{ROOT}.client": (f"{ROOT}.kernel", f"{ROOT}.adapters", f"{ROOT}.host", f"{ROOT}.evaluation"),
}
#: The package no other module of the package imports.
CLIENT = f"{ROOT}.client"
#: Libraries of the client's own extra: imported by the client alone.
CLIENT_ONLY = ("rich",)
#: The agent's LangChain stack, with the only modules that may import each part: the framework by the kernel's agent
#: package and the Bedrock chat adapter, the provider integration by that adapter alone.
AGENT = f"{ROOT}.kernel.agent"
BEDROCK_CHAT = f"{ROOT}.adapters.bedrock_chat"
LANGCHAIN_ONLY = {
    "langchain": (AGENT, BEDROCK_CHAT),
    "langchain_core": (AGENT, BEDROCK_CHAT),
    "langgraph": (AGENT, BEDROCK_CHAT),
    "langsmith": (AGENT, BEDROCK_CHAT),
    "langchain_aws": (BEDROCK_CHAT,),
}


def module_name(path: Path, src: Path) -> tuple[str, bool]:
    """The module's dotted name, and whether it is a package's __init__."""
    parts = list(path.relative_to(src).with_suffix("").parts)
    if parts[-1] == "__init__":
        return ".".join(parts[:-1]), True
    return ".".join(parts), False


def imported(node: ast.AST, module: str, is_package: bool) -> list[str]:
    """The absolute modules an import statement names."""
    if isinstance(node, ast.Import):
        return [alias.name for alias in node.names]
    if isinstance(node, ast.ImportFrom):
        if node.level == 0:
            base = node.module or ""
        else:
            package = module.split(".") if is_package else module.split(".")[:-1]
            anchor = package[: len(package) - (node.level - 1)]
            base = ".".join([*anchor, *([node.module] if node.module else [])])
        # `from x import y` may import the module x.y: both are named
        return [base, *(f"{base}.{alias.name}" for alias in node.names if alias.name != "*")]
    return []


def _dynamic(node: ast.AST) -> bool:
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    return (isinstance(func, ast.Name) and func.id == "__import__") or (
        isinstance(func, ast.Attribute) and func.attr == "import_module"
    )


def tool_modules(src: Path) -> tuple[str, ...]:
    """The names a module of tools/ is imported by: `tools` itself, and each script's (tools/ sits beside src/)."""
    tools = Path(src).parent / "tools"
    return ("tools", *sorted(p.stem for p in tools.glob("*.py"))) if tools.is_dir() else ("tools",)


def violations(src: Path) -> list[str]:
    """Every breach of the contract under `src` (the folder that holds the workflow_kernel package)."""
    src = Path(src)
    tools = tool_modules(src)
    out = []
    for path in sorted((src / ROOT).rglob("*.py")):
        module, is_package = module_name(path, src)
        rules = [
            (owner, banned) for owner, banned in FORBIDDEN.items() if module == owner or module.startswith(owner + ".")
        ]
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        relative = path.relative_to(src).as_posix()
        for node in ast.walk(tree):
            if _dynamic(node):
                if rules:
                    out.append(
                        f"{relative}:{node.lineno}: {module} -> a dynamic import, which the contract cannot check"
                    )
                continue
            for name in imported(node, module, is_package):
                if any(name == t or name.startswith(t + ".") for t in tools):
                    out.append(f"{relative}:{node.lineno}: {module} -> {name}, a script of tools/")
                in_client = module == CLIENT or module.startswith(CLIENT + ".")
                if not in_client and (name == CLIENT or name.startswith(CLIENT + ".")):
                    out.append(f"{relative}:{node.lineno}: {module} -> {name}, the client")
                if not in_client and any(name == lib or name.startswith(lib + ".") for lib in CLIENT_ONLY):
                    out.append(f"{relative}:{node.lineno}: {module} -> {name}, a library of the client alone")
                for lib, owners in LANGCHAIN_ONLY.items():
                    if (name == lib or name.startswith(lib + ".")) and not any(
                        module == owner or module.startswith(owner + ".") for owner in owners
                    ):
                        out.append(
                            f"{relative}:{node.lineno}: {module} -> {name}, which only {', '.join(owners)} import"
                        )
                for _, banned in rules:
                    if any(name == b or name.startswith(b + ".") for b in banned):
                        out.append(f"{relative}:{node.lineno}: {module} -> {name}")
    return sorted(set(out))


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    found = violations(Path(args[0]) if args else Path(__file__).resolve().parents[1] / "src")
    for line in found:
        print(line)
    print(f"import contract: {len(found)} violation{'s' if len(found) != 1 else ''}")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
