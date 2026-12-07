"""A placeholder pack's index (the pack contract): index.yaml over a placeholder methods folder, with system s's
fixture code and specification, and placeholder judge guidance and class gates, every part pinned. A command takes its
root as --pack, and a set's root as --set."""

import hashlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "clauses"))

from helpers import EXAMPLE, MATERIAL, dump  # noqa: E402

from workflow_kernel.kernel.folders import FsFolder  # noqa: E402
from workflow_kernel.kernel.syntax import folder_hash  # noqa: E402
from workflow_kernel.packs import pack as packs  # noqa: E402

#: A placeholder fixture: it publishes the contracts it is given and echoes each request.
FIXTURE_CODE = '''"""A placeholder fixture: it publishes its contracts and echoes each request."""


class Echo:
    name = "placeholder-fixture"
    version = "1"

    def __init__(self, data, contracts):
        self.data, self._contracts = data, contracts or {}

    def operations(self):
        return frozenset({"lookup"})

    def contracts(self):
        return dict(self._contracts)

    def call(self, operation, request):
        return {"echo": request}


def fixture(data, contracts=None):
    return Echo(data, contracts)
'''
#: Placeholder judge guidance: one text per task.
GUIDANCE = {key: f"GUIDANCE-{key}" for key in ("status", "sentence", "simulator", "support")}
PARTS = ("systems/s.md", "systems/s.py", "judge/guidance.yaml", "judge/class-gates.yaml")


def index_over(base: Path, **more) -> Path:
    """index.yaml at `base`, over base/methods (holding the placeholder method m, written if absent), every part
    pinned; `more` adds or replaces index keys. Returns `base`, the pack's root."""
    base = Path(base)
    if not (base / "methods" / "m").is_dir():
        (base / "methods" / "m" / "material").mkdir(parents=True)
        (base / "methods" / "m" / "method.yaml").write_text(dump(EXAMPLE))
        (base / "methods" / "m" / "material" / "k.yaml").write_text(dump(MATERIAL))
    (base / "systems").mkdir(exist_ok=True)
    (base / "judge").mkdir(exist_ok=True)
    (base / "systems" / "s.md").write_text("s publishes its contracts and echoes each request.\n")
    (base / "systems" / "s.py").write_text(FIXTURE_CODE)
    (base / "judge" / "guidance.yaml").write_text(dump(GUIDANCE))
    (base / "judge" / "class-gates.yaml").write_text((Path(__file__).parent / "class-gates.yaml").read_text())
    pins = {f"methods/{m.name}": folder_hash(FsFolder(m)) for m in sorted((base / "methods").iterdir()) if m.is_dir()}
    pins.update({rel: hashlib.sha256((base / rel).read_bytes()).hexdigest() for rel in PARTS})
    index = {
        "name": "placeholder",
        "methods": "methods",
        "systems": {"s": {"spec": "systems/s.md", "code": "systems/s.py"}},
        "judge": {"guidance": "judge/guidance.yaml", "class_gates": "judge/class-gates.yaml"},
        "frozen_inputs": {"m": "methods/m"},
        "pins": pins,
        **more,
    }
    (base / "index.yaml").write_text(dump(index))
    return base


def loaded(base: Path) -> packs.PackIndex:
    index, problems = packs.load_index(base)
    assert problems == [] and index is not None, problems
    return index


def frozen_of(index: packs.PackIndex) -> dict[str, str]:
    """The frozen inputs a register written against this pack records: each part's hash, as the index pins it."""
    return {name: index.part_hash(path) for name, path in index.frozen_inputs.items()}
