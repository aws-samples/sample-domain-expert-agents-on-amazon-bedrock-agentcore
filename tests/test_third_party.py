"""THIRD-PARTY-LICENSES lists every dependency uv.lock pins, and nothing else: nothing is bundled, each installs under
its own licence."""

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def normal(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


#: Where the infrastructure app's section begins: the package's dependencies are listed above it, the app's below.
INFRA = "The infrastructure app (infra/"


def listed(part: str) -> dict[str, str]:
    out = {}
    for line in part.splitlines():
        match = re.match(r"^  (\S+)(?: \([^)]*\))?\s{2,}(\S.*)$", line)
        if match:
            out[normal(match.group(1))] = match.group(2)
    return out


def sections() -> tuple[str, str]:
    package, _, infra = (ROOT / "THIRD-PARTY-LICENSES").read_text().partition(INFRA)
    return package, infra


def test_every_locked_dependency_is_listed_with_a_licence():
    locked = {normal(p["name"]) for p in tomllib.loads((ROOT / "uv.lock").read_text())["package"]}
    locked.discard("workflow-kernel")
    found = listed(sections()[0])
    assert set(found) == locked
    assert all(found.values())


def test_every_dependency_the_infrastructure_app_locks_is_listed_with_a_licence():
    import json

    locked = {normal(p["name"]) for p in tomllib.loads((ROOT / "infra" / "uv.lock").read_text())["package"]}
    locked.discard("workflow-kernel-infra")
    npm = json.loads((ROOT / "infra" / "package-lock.json").read_text())["packages"]
    locked |= {normal(path.rsplit("node_modules/", 1)[1]) for path in npm if path}
    found = listed(sections()[1])
    assert set(found) == locked
    assert all(found.values())
