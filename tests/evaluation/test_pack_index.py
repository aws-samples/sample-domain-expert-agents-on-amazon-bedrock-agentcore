"""The pack contract's loading (framework §1): a pack's index pins every part and is refused on one that is unpinned
or changed; a set loaded with its index binds each system to its pack's fixture code, run only as the pinned bytes;
every set's hashes pin its pack.yaml and schedule; and a batch refuses what its pack does not serve."""

import hashlib
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "clauses"))
sys.path.insert(0, str(Path(__file__).parent))

from helpers import dump  # noqa: E402
from placeholder_pack import index_over, loaded  # noqa: E402
from test_runner import agent, pack_with_contracts, write_pack  # noqa: E402

from workflow_kernel.adapters.scripted import Scripted, say  # noqa: E402
from workflow_kernel.evaluation.batch import run_batch  # noqa: E402
from workflow_kernel.evaluation.judge import Judge  # noqa: E402
from workflow_kernel.kernel import yamlio  # noqa: E402
from workflow_kernel.packs import fixtures  # noqa: E402
from workflow_kernel.packs import pack as packs  # noqa: E402

MODELS = {"agent": {"model": "scripted"}, "simulator": {"model": "scripted"}}


def sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def rewrite_index(base: Path, change) -> None:
    index, _ = yamlio.load((base / "index.yaml").read_text())
    change(index)
    (base / "index.yaml").write_text(dump(index))


def test_a_packs_index_loads_with_every_part_pinned(tmp_path):
    index = loaded(index_over(tmp_path))
    assert index.name == "placeholder" and index.methods_root == tmp_path / "methods"
    assert index.systems["s"] == packs.System(tmp_path / "systems" / "s.md", tmp_path / "systems" / "s.py")
    assert (index.guidance, index.class_gates) == (
        tmp_path / "judge" / "guidance.yaml",
        tmp_path / "judge" / "class-gates.yaml",
    )
    assert index.frozen_inputs == {"m": tmp_path / "methods" / "m"}


@pytest.mark.parametrize(
    "case, change, problem",
    [
        ("unpinned method", lambda i: i["pins"].pop("methods/m"), "methods/m is not pinned"),
        ("unpinned code", lambda i: i["pins"].pop("systems/s.py"), "systems/s.py is not pinned"),
        ("unpinned guidance", lambda i: i["pins"].pop("judge/guidance.yaml"), "judge/guidance.yaml is not pinned"),
        ("wrong pin", lambda i: i["pins"].update({"judge/class-gates.yaml": "0" * 64}), "not the pinned"),
        ("a pin of nothing", lambda i: i["pins"].update({"judge/other.yaml": "0" * 64}), "does not hold"),
        ("outside the pack", lambda i: i["judge"].update(guidance="../guidance.yaml"), "inside the pack"),
        ("unknown key", lambda i: i.update(extra=1), "unknown key extra"),
        ("frozen input unpinned", lambda i: i["frozen_inputs"].update(f="systems"), "does not pin"),
        ("bad lexicon entry", lambda i: i.update(lexicon=[{"term": "x", "case": "loose"}]), "lexicon entry"),
        ("bad set pin", lambda i: i.update(sets={"d": {"register_sha256": "x"}}), "sets maps each set"),
        ("bad allowlist", lambda i: i.update(allowlist=[{"sha256": "0" * 64}]), "allowlist lists"),
        ("no such public input", lambda i: i.update(public_inputs=["nope"]), "a public input"),
    ],
)
def test_a_part_unpinned_or_changed_refuses_the_pack(tmp_path, case, change, problem):
    base = index_over(tmp_path)
    (tmp_path.parent / "guidance.yaml").write_text("x: y\n")
    rewrite_index(base, change)
    index, problems = packs.load_index(base)
    assert index is None and any(problem in p for p in problems), (case, problems)


def test_an_edited_part_refuses_the_pack_until_its_pin_is_edited_too(tmp_path):
    base = index_over(tmp_path)
    (base / "systems" / "s.py").write_text((base / "systems" / "s.py").read_text() + "\n# edited\n")
    index, problems = packs.load_index(base)
    assert index is None and problems == [
        f"pack index: systems/s.py has hash {sha(base / 'systems' / 's.py')}, not the pinned "
        f"{yamlio.load((base / 'index.yaml').read_text())[0]['pins']['systems/s.py']}"
    ]


def test_a_set_loaded_with_its_index_binds_each_system_to_its_packs_fixture_and_pins_it(tmp_path):
    root, _ = pack_with_contracts(tmp_path)
    index = loaded(index_over(tmp_path))
    pack, problems = packs.load(root, index=index)
    assert problems == [] and pack.index is index and pack.fixtures == {"s": index.systems["s"]}
    assert pack.hashes["fixture:s"] == sha(tmp_path / "systems" / "s.md")
    assert pack.hashes["fixture-code:s"] == sha(tmp_path / "systems" / "s.py")


def test_a_set_binding_a_system_its_pack_has_no_fixture_for_is_refused(tmp_path):
    root, _ = pack_with_contracts(tmp_path)
    base = index_over(tmp_path, systems={})
    pack, problems = packs.load(root, index=loaded(base))
    assert pack is None and problems == ["pack: the set binds s, a system its pack has no fixture for"]


def test_the_sets_fixture_spec_pin_is_checked_against_its_packs_fixture_specification(tmp_path):
    root, _ = pack_with_contracts(tmp_path)
    manifest, _ = yamlio.load((root / "pack.yaml").read_text())
    manifest["fixture_spec"] = "0" * 64
    (root / "pack.yaml").write_text(dump(manifest))
    pack, problems = packs.load(root, index=loaded(index_over(tmp_path)))
    assert pack is None and problems == [
        f"pack: the fixture spec has hash {sha(tmp_path / 'systems' / 's.md')}, not the pinned {'0' * 64}"
    ]


def test_every_sets_hashes_pin_its_pack_yaml_and_its_schedule(tmp_path):
    root, methods = write_pack(tmp_path)
    pack, _ = packs.load(root, methods)
    assert (pack.hashes["set"], pack.hashes["schedule"]) == (sha(root / "pack.yaml"), sha(root / "schedule.yaml"))
    schedule, _ = yamlio.load((root / "schedule.yaml").read_text())
    schedule["sessions"][1]["date"] = "2026-03-09"
    (root / "schedule.yaml").write_text(dump(schedule))
    edited, _ = packs.load(root, methods)
    assert edited.hashes["schedule"] != pack.hashes["schedule"] and edited.hashes["set"] == pack.hashes["set"]


def test_a_batch_refuses_a_set_whose_system_no_fixture_serves(tmp_path):
    root, methods = pack_with_contracts(tmp_path)
    summary = run_batch(
        root, methods, tmp_path / "out", n=1, agent=lambda: Scripted(agent()), simulator=lambda: None, models=MODELS
    )
    assert summary == {"invalid": ["pack: the set binds s, which no fixture of its pack serves"]}
    assert not (tmp_path / "out").exists()


def test_a_batch_with_its_index_refuses_a_judge_not_shown_its_packs_guidance(tmp_path):
    root, _ = pack_with_contracts(tmp_path)
    index = loaded(index_over(tmp_path))
    other = tmp_path / "other.yaml"
    other.write_text(dump({key: "OTHER" for key in ("status", "sentence", "simulator", "support")}))
    summary = run_batch(
        root,
        None,
        tmp_path / "out",
        n=1,
        agent=lambda: Scripted(agent()),
        simulator=lambda: Scripted([say("PASS")] * 40),
        models=MODELS,
        judge=Judge(Scripted([]), guidance=other),
        index=index,
    )
    assert (
        f"judge: it is shown guidance {sha(other)}, not its pack's guidance {sha(index.guidance)}"
        in (summary["invalid"])
    )


def test_a_batch_with_its_index_refuses_a_judge_not_gated_by_its_packs_class_gates(tmp_path):
    """Shown its pack's guidance, a judge whose calibration is gated by another table, or by none, is refused before
    anything runs, as one shown other guidance is."""
    root, _ = pack_with_contracts(tmp_path)
    index = loaded(index_over(tmp_path))
    other = tmp_path / "other-gates.yaml"
    other.write_bytes(index.class_gates.read_bytes())  # the same table, but not the pack's file
    for gates in (other, None):
        summary = run_batch(
            root,
            None,
            tmp_path / "out",
            n=1,
            agent=lambda: Scripted(agent()),
            simulator=lambda: Scripted([say("PASS")] * 40),
            models=MODELS,
            judge=Judge(Scripted([]), guidance=index.guidance, class_gates=gates),
            index=index,
        )
        assert (
            f"judge: its calibration is gated by {gates}, not its pack's class gates {index.class_gates}"
            in summary["invalid"]
        ), summary
        assert not (tmp_path / "out").exists()


def test_an_index_with_no_judge_loads_and_the_evaluation_refuses_it(tmp_path):
    """The judge is optional to load a pack: a host serves a pack and never judges. The evaluation requires it, and
    refuses a pack whose index gives none before anything runs, from the command line and from a batch alike."""
    from workflow_kernel.evaluation.__main__ import _judged

    root, _ = pack_with_contracts(tmp_path)
    base = index_over(tmp_path)

    def drop_judge(index):
        index.pop("judge")
        index["pins"] = {k: v for k, v in index["pins"].items() if not k.startswith("judge/")}

    rewrite_index(base, drop_judge)
    index = loaded(base)
    assert index.guidance is None and index.class_gates is None
    assert _judged(index, []) == (None, [packs.JUDGE_REQUIRED])
    summary = run_batch(
        root,
        None,
        tmp_path / "out",
        n=1,
        agent=lambda: Scripted(agent()),
        simulator=lambda: Scripted([say("PASS")] * 40),
        models=MODELS,
        judge=Judge(Scripted([])),
        index=index,
    )
    assert packs.JUDGE_REQUIRED in summary["invalid"], summary
    assert not (tmp_path / "out").exists()


def test_a_judge_given_a_packs_guidance_is_shown_it_and_pins_it(tmp_path):
    index = loaded(index_over(tmp_path))
    from workflow_kernel.evaluation.judge import CORE_PATH, assemble, load_definitions

    judge = Judge(Scripted([]), guidance=index.guidance)
    assert judge.definitions == assemble(load_definitions(CORE_PATH)[0], yamlio.load(index.guidance.read_text())[0])
    assert judge.instrument == {"core": sha(CORE_PATH), "guidance": sha(index.guidance)}


def test_a_fixtures_code_runs_only_as_the_pinned_bytes(tmp_path):
    base = index_over(tmp_path)
    code, data = base / "systems" / "s.py", tmp_path / "data.yaml"
    data.write_text(dump({"items": ["i1"]}))
    target = fixtures.bind(code, data, None, sha(code))
    assert target.name == "placeholder-fixture" and target.call("lookup", {"item": "i1"}) == {"echo": {"item": "i1"}}
    with pytest.raises(ValueError, match="not the pinned"):
        fixtures.bind(code, data, None, "0" * 64)


def test_a_registers_frozen_inputs_name_those_its_packs_index_gives():
    from registers import register

    from workflow_kernel.evaluation.register import validate

    built = register()
    assert validate(built) == [] and validate(built, ["m"]) == []
    assert validate(built, ["m", "n"]) == ["frozen_inputs maps m, n to its hash"]
    assert validate(dict(built, frozen_inputs={})) == ["frozen_inputs maps each frozen input to its hash"]


def test_a_batch_validates_its_register_against_its_packs_frozen_input_names(tmp_path):
    from registers import register

    root, _ = pack_with_contracts(tmp_path)
    index = loaded(index_over(tmp_path, frozen_inputs={"m": "methods/m", "s": "systems/s.md"}))
    sealed = tmp_path / "register.yaml"
    sealed.write_text(dump(register()))
    summary = run_batch(
        root,
        None,
        tmp_path / "out",
        n=1,
        agent=lambda: Scripted(agent()),
        simulator=lambda: Scripted([say("PASS")] * 40),
        models=MODELS,
        register=sealed,
        index=index,
    )
    assert summary == {"invalid": ["register: frozen_inputs maps m, s to its hash"]}


def test_a_registers_frozen_input_hashes_must_be_its_packs_parts():
    from registers import register

    from workflow_kernel.evaluation.register import validate

    built = register()
    pins = {"m": "a" * 64}
    assert validate(dict(built, frozen_inputs={"m": "a" * 64}), pins) == []
    assert validate(dict(built, frozen_inputs={"m": "b" * 64}), pins) == [
        f"frozen_inputs.m records {'b' * 64}, but the pack's m has hash {'a' * 64}"
    ]


def test_a_batch_refuses_a_register_written_against_another_freeze(tmp_path):
    from placeholder_pack import frozen_of
    from registers import register

    root, _ = pack_with_contracts(tmp_path)
    index = loaded(index_over(tmp_path))
    sealed = tmp_path / "register.yaml"
    sealed.write_text(dump(dict(register(), frozen_inputs={"m": "0" * 64})))
    common = dict(
        n=1, agent=lambda: Scripted(agent()), simulator=lambda: Scripted([say("PASS")] * 40), models=MODELS, index=index
    )
    summary = run_batch(root, None, tmp_path / "out", register=sealed, **common)
    pinned = frozen_of(index)["m"]
    assert summary == {"invalid": [f"register: frozen_inputs.m records {'0' * 64}, but the pack's m has hash {pinned}"]}
    sealed.write_text(dump(dict(register(), frozen_inputs=frozen_of(index))))
    assert "invalid" not in run_batch(root, None, tmp_path / "out2", register=sealed, **common)
