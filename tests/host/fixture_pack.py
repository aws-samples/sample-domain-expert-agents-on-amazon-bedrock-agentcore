"""A small pack and set of the tests' own, in the pack contract's layout: the placeholder method `m` with its packaged
material `k`, and a fixture system `s` whose code keeps state (each `change` numbers its ref), as a pack's fixture
may. The host binds them as it binds a real pack's (host/app.py, `bound`)."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "clauses"))

from helpers import CONTRACTS, method_files  # noqa: E402

from workflow_kernel.kernel.folders import FsFolder  # noqa: E402
from workflow_kernel.kernel.syntax import folder_hash  # noqa: E402

#: The fixture's code: `find` reads the set's data, `change` numbers its ref by the changes made so far.
CODE = """import json


def fixture(data, contracts=None):
    return Counter(data, contracts)


class Counter:
    name = "counter"
    version = "1"

    def __init__(self, data, contracts):
        self.found, self.changes = list(data.get("found", [])), 0
        self._contracts = json.loads(json.dumps(contracts or {}))

    def operations(self):
        return frozenset({"find", "change"})

    def contracts(self):
        return json.loads(json.dumps(self._contracts))

    def call(self, operation, request):
        if operation == "change":
            self.changes += 1
            return {"ref": "c" + str(self.changes)}
        return {"found": list(self.found), "changes": self.changes}
"""


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def make(root: Path, found=("i",)) -> tuple[Path, Path, Path]:
    """The pack's root, its set's root and its methods root, under `root`."""
    pack, methods = root / "pack", root / "pack" / "methods"
    for name, text in method_files().items():
        write(methods / "m" / name, text)
    write(pack / "systems" / "s.md", "The fixture s: find reads the set's data; change numbers its ref.\n")
    write(pack / "systems" / "s.py", CODE)
    write(pack / "judge" / "guidance.yaml", "{}\n")
    write(pack / "judge" / "class-gates.yaml", "{}\n")
    pins = {"methods/m": folder_hash(FsFolder(methods / "m"))}
    for rel in ("systems/s.md", "systems/s.py", "judge/guidance.yaml", "judge/class-gates.yaml"):
        pins[rel] = sha256(pack / rel)
    index = {
        "name": "fixture",
        "methods": "methods",
        "systems": {"s": {"spec": "systems/s.md", "code": "systems/s.py"}},
        "judge": {"guidance": "judge/guidance.yaml", "class_gates": "judge/class-gates.yaml"},
        "pins": pins,
    }
    write(pack / "index.yaml", yaml.safe_dump(index, sort_keys=False))
    chosen = pack / "sets" / "dev"
    write(chosen / "s.yaml", yaml.safe_dump({"found": list(found)}))
    contract = write(chosen / "s-contract.json", json.dumps(CONTRACTS, indent=2))
    manifest = {
        "pack": "fixture",
        "set": "dev",
        "methods": [{"name": "m", "hash": pins["methods/m"]}],
        "systems": {"s": "s.yaml"},
        "packaged": {"k": "m/material/k.yaml"},
        "contracts": {"s": {"file": "s-contract.json", "sha256": sha256(contract)}},
        "admin": "u1",
        "members": {},
    }
    write(chosen / "pack.yaml", yaml.safe_dump(manifest, sort_keys=False))
    write(chosen / "schedule.yaml", yaml.safe_dump({"sessions": []}))
    return pack, chosen, methods
