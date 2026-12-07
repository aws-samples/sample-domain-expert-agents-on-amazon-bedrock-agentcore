"""The host's image, checked statically (host design 2 and 4; the image is built only at deployment): base images
pinned by digest for ARM64, a non-root user, no secret, nothing of tools/ (the local host, the platform model, the
preflight, the provisioning tool) copied in, and a package that cannot hold their code."""

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCKERFILE = ROOT / "Dockerfile"
#: The scripts of tools/ that run beside a host (the launcher and the platform model): none may reach the image. The
#: import contract keeps every script of tools/ out of the package besides.
TOOLS = ("local_host", "session_pins")


def instructions(text: str) -> list[tuple[str, str]]:
    """Each instruction as (keyword, its arguments), continuation lines joined, comments dropped."""
    joined = re.sub(r"\\\n\s*", " ", "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#")))
    return [(m[1].upper(), m[2].strip()) for m in re.finditer(r"^\s*([A-Za-z]+)\s+(.*)$", joined, re.M)]


def stages(text: str) -> list[list[tuple[str, str]]]:
    out: list[list[tuple[str, str]]] = []
    for keyword, args in instructions(text):
        if keyword == "FROM":
            out.append([])
        out[-1].append((keyword, args))
    return out


def test_every_base_image_is_pinned_by_digest_for_arm64():
    froms = [args for keyword, args in instructions(DOCKERFILE.read_text()) if keyword == "FROM"]
    assert froms
    for args in froms:
        assert "--platform=linux/arm64" in args, args
        assert re.search(r"@sha256:[0-9a-f]{64}(\s|$)", args), args


def test_every_base_image_comes_from_amazon_ecr_public():
    """The base images are pulled from Amazon ECR Public alone (its mirror of the Docker official images), never from
    another registry, and no stage copies from an image of one."""
    found = instructions(DOCKERFILE.read_text())
    for args in [args for keyword, args in found if keyword == "FROM"]:
        image = next(a for a in args.split() if not a.startswith("--"))
        assert image.startswith("public.ecr.aws/docker/library/"), image
    assert not [
        args for keyword, args in found if keyword == "COPY" and "--from=" in args and "--from=build" not in args
    ]


def test_uv_comes_from_pypi_its_version_pinned_and_its_wheels_hashes_required():
    """uv, which installs the package from uv.lock, is installed with pip from PyPI: its version pinned, its wheels'
    SHA-256 required (pip refuses any other bytes), and never built from a source distribution."""
    (install,) = [args for keyword, args in instructions(DOCKERFILE.read_text()) if keyword == "RUN" and "pip " in args]
    assert "--require-hashes" in install and "--only-binary=:all:" in install, install
    assert re.search(r"'uv==\d+\.\d+\.\d+'", install), install
    assert len(re.findall(r"'--hash=sha256:[0-9a-f]{64}'", install)) >= 1, install


def test_the_image_runs_as_a_non_root_user_with_the_packages_entry_point():
    final = stages(DOCKERFILE.read_text())[-1]
    users = [args for keyword, args in final if keyword == "USER"]
    assert users and users[-1] not in ("0", "root", "0:0")
    assert [args for keyword, args in final if keyword == "CMD"] == ['["workflow-kernel-host"]']
    entry = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["scripts"]["workflow-kernel-host"]
    assert entry == "workflow_kernel.host.app:main"


def test_nothing_of_tools_is_copied_in():
    for keyword, args in instructions(DOCKERFILE.read_text()):
        assert keyword != "ADD", "COPY only: ADD fetches and unpacks"
        if keyword == "COPY":
            sources = [a for a in args.split() if not a.startswith("--")][:-1]
            for source in sources:
                assert not source.strip("./").startswith("tools"), source
                assert not any(name in source for name in TOOLS), source
    text = DOCKERFILE.read_text()
    assert not any(name in line for line in text.splitlines() if not line.lstrip().startswith("#") for name in TOOLS)


def test_the_build_context_keeps_tools_out():
    lines = [line.strip() for line in (ROOT / ".dockerignore").read_text().splitlines()]
    rules = [line for line in lines if line and not line.startswith("#")]
    assert rules[0] == "*"  # everything is excluded, then only what the image needs is let back in
    assert not any(rule.startswith("!") and rule[1:].strip("/").startswith("tools") for rule in rules)


def test_no_secret_is_set_in_the_image():
    for keyword, args in instructions(DOCKERFILE.read_text()):
        if keyword in ("ENV", "ARG"):
            names = re.findall(r"([A-Za-z_][A-Za-z0-9_]*)=", args) or args.split()[:1]
            for name in names:
                assert not re.search(r"SECRET|TOKEN|PASSWORD|CREDENTIAL|ACCESS_KEY|^AWS_", name, re.I), name


def test_the_package_cannot_hold_a_script_of_tools():
    config = tomllib.loads((ROOT / "pyproject.toml").read_text())["tool"]["setuptools"]
    assert config["packages"]["find"]["where"] == ["src"]  # tools/ is never a package of the wheel
    for path in (ROOT / "src" / "workflow_kernel").rglob("*"):  # the package: what the wheel holds
        if path.is_file() and path.suffix in (".py", ".typed", ".yaml", ".json", ".txt"):
            text = path.read_text(encoding="utf-8")
            assert not any(name in text for name in TOOLS), path


def test_only_the_image_sets_the_listener_to_every_interface():
    final = stages(DOCKERFILE.read_text())[-1]
    env = " ".join(args for keyword, args in final if keyword == "ENV")
    assert "WORKFLOW_KERNEL_HOST=0.0.0.0" in env
    assert "-p 127.0.0.1:8080:8080" in DOCKERFILE.read_text()  # the documented local run publishes to loopback only


def _closure(extras: tuple[str, ...]) -> set[str]:
    """Every package uv.lock installs for the project with these extras: the project's dependencies and its extras',
    then each one's own, an extra of a dependency included."""
    packages = {p["name"]: p for p in tomllib.loads((ROOT / "uv.lock").read_text())["package"]}
    project = packages["workflow-kernel"]
    todo = list(project.get("dependencies", []))
    for extra in extras:
        todo += project["optional-dependencies"][extra]
    found: set[str] = set()
    while todo:
        dependency = todo.pop()
        if dependency["name"] in found and not dependency.get("extra"):
            continue
        found.add(dependency["name"])
        package = packages[dependency["name"]]
        todo += package.get("dependencies", [])
        for extra in dependency.get("extra", []):
            todo += package.get("optional-dependencies", {}).get(extra, [])
    return found


def test_the_clients_screen_library_never_reaches_the_image():
    """The image installs the `host` extra alone from uv.lock; rich and what it brings come with the `client` extra
    alone, so none of them is in the image."""
    (sync,) = [args for keyword, args in instructions(DOCKERFILE.read_text()) if keyword == "RUN" and "uv " in args]
    assert re.findall(r"--extra\s+(\S+)", sync) == ["host"]
    screen = {"rich", "markdown-it-py", "mdurl"}
    assert screen <= _closure(("client",))
    assert not screen & _closure(("host",))


def _pack_copies() -> dict[str, str]:
    """What the image copies of the pack: each source, by its path relative to the pack's root, to its target. The
    pack's root is read from the Dockerfile itself (the source of /app/pack/index.yaml), so this test names no pack."""
    copies = {}
    for keyword, args in instructions(DOCKERFILE.read_text()):
        if keyword == "COPY" and "/app/pack" in args:
            *sources, target = [a for a in args.split() if not a.startswith("--")]
            copies.update({source: target for source in sources})
    (index,) = [source for source, target in copies.items() if target == "/app/pack/index.yaml"]
    root = index.rsplit("/", 1)[0]
    return {source.removeprefix(root + "/"): target for source, target in copies.items()}, root


def _env() -> dict[str, str]:
    return dict(re.findall(r"(WORKFLOW_KERNEL_[A-Z_]+)=(\S+)", DOCKERFILE.read_text()))


def _served_set() -> str:
    """The set the image serves, relative to the pack's root: read from the Dockerfile's WORKFLOW_KERNEL_SET, as the
    pack's root is read from its COPY lines, so this test names no set either. It lies under /app/pack, a folder of
    the pack's sets."""
    served = _env()["WORKFLOW_KERNEL_SET"]
    assert re.fullmatch(r"/app/pack/sets/[A-Za-z0-9_-]+", served), served
    return served.removeprefix("/app/pack/")


#: A file no image may hold, wherever it lands under the pack: a register, a calibration set, or a batch's runs.
FORBIDDEN = re.compile(r"(?i)(^|/)(registers?(/|\.ya?ml$)|[^/]*calibration[^/]*$|runs?/|batch[^/]*/)|\.jsonl$")


def _image_pack(tmp: Path) -> Path:
    """The pack as the image holds it: each COPY source of the pack, copied to its place under `tmp`."""
    import shutil

    copies, root = _pack_copies()
    for rel, target in copies.items():
        source, place = ROOT / root / rel, tmp / target.removeprefix("/app/pack/").rstrip("/")
        if source.is_dir():
            shutil.copytree(source, place)
        else:
            place = place / source.name if target.endswith("/") else place
            place.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, place)
    return tmp


def test_the_image_holds_exactly_the_files_the_packs_loader_requires(tmp_path):
    """The host loads its systems through the pack's index and the set loader, which require every part the index
    pins, declares a public input or releases, and the set's manifest, schedule, data and contract: the image holds
    those files, each where the pack places it, and nothing else of the pack."""
    import yaml

    _, root = _pack_copies()
    pack = ROOT / root
    index = yaml.safe_load((pack / "index.yaml").read_text())
    chosen = _served_set()
    manifest = yaml.safe_load((pack / chosen / "pack.yaml").read_text())
    schedule = yaml.safe_load((pack / chosen / "schedule.yaml").read_text())

    def files(rel: str) -> set[str]:
        path = pack / rel
        return {p.relative_to(pack).as_posix() for p in path.rglob("*") if p.is_file()} if path.is_dir() else {rel}

    required = {"index.yaml", f"{chosen}/pack.yaml", f"{chosen}/schedule.yaml"}
    for rel in (*index["pins"], *index.get("public_inputs", []), *index.get("released", []), *index.get("derived", [])):
        required |= files(rel)
    required |= {f"{chosen}/{data}" for data in manifest["systems"].values()}
    required |= {
        (Path(chosen) / c["file"]).as_posix().replace(f"{chosen}/../", "sets/") for c in manifest["contracts"].values()
    }
    required |= {f"{chosen}/{rel}" for rel in manifest["members"].values()}
    required |= {  # each document the schedule brings, which the set loader requires as the schedule names it
        f"{chosen}/{item['document']['file']}"
        for session in schedule["sessions"]
        for item in session["items"]
        if "document" in item
    }
    held = {
        p.relative_to(tmp_path / "pack").as_posix() for p in _image_pack(tmp_path / "pack").rglob("*") if p.is_file()
    }
    assert held == {r for r in required if not r.endswith(".pyc")}
    env = _env()
    assert env["WORKFLOW_KERNEL_PACK"] == "/app/pack" and env["WORKFLOW_KERNEL_SET"] == f"/app/pack/{chosen}"
    assert f"{chosen}/pack.yaml" in held and f"{chosen}/schedule.yaml" in held  # a set folder the image holds
    assert env["WORKFLOW_KERNEL_METHODS"] == f"/app/pack/{index['methods']}"


def test_what_the_image_holds_of_the_pack_loads_on_its_own(tmp_path):
    """Copied alone, the image's part of the pack passes the index's pins and the set loader, as the host loads it at
    start: nothing the loader needs is left out, so a part the host does not serve is never needed either."""
    from workflow_kernel.packs.pack import load, load_index

    pack = _image_pack(tmp_path / "pack")
    index, problems = load_index(pack)
    loaded, more = load(pack / _served_set(), index=index) if index is not None else (None, [])
    assert problems + more == [] and loaded is not None


def test_no_register_calibration_set_or_run_reaches_the_image(tmp_path):
    """The set's answer key, its calibration items and its runs are published in the pack, never put in the image:
    no file the image copies is one, by its name or by its shape (a register holds traps; calibration items and runs
    are JSON lines), wherever it lands under the pack."""
    import yaml

    pack = _image_pack(tmp_path / "pack")
    held = [p for p in pack.rglob("*") if p.is_file()]
    assert held
    for path in held:
        rel = path.relative_to(pack).as_posix()
        assert not FORBIDDEN.search(rel), rel
        if path.suffix in (".yaml", ".yml"):
            loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
            assert not (isinstance(loaded, dict) and "traps" in loaded), f"{rel} is shaped as a register"


def test_the_build_context_lets_in_only_what_the_image_copies_of_the_pack():
    copies, root = _pack_copies()
    rules = [line.strip() for line in (ROOT / ".dockerignore").read_text().splitlines() if line.strip()]
    let_in = {rule[1:].rstrip("/").removeprefix(root + "/") for rule in rules if rule.startswith("!" + root)}
    assert let_in == set(copies)
    others = [rule for rule in rules if rule.startswith("!") and "eval" in rule and not rule.startswith("!" + root)]
    assert others == []  # no other pack, and nothing else of the evaluation
