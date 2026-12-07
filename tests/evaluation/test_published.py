"""A pack's published scoring material (evaluation.published): a set's register under the pack's scoring/<set>/, used
only as the register its index pins; its calibration set there when the pack publishes one, and said plainly when it
does not; a path on the command line always wins; and the commands that score or calibrate take them by default."""

import hashlib
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "clauses"))
sys.path.insert(0, str(Path(__file__).parent))

from helpers import dump  # noqa: E402

from workflow_kernel.evaluation import published as pub  # noqa: E402
from workflow_kernel.evaluation.__main__ import main  # noqa: E402

REGISTER = "register: dev\ntraps: []\n"


def a_pack(tmp_path: Path, pin: str | None = "match", items: bool = False) -> tuple[Path, Path]:
    """A pack root whose index pins (or not) set dev's register, with set dev's register published under scoring/dev/,
    and its calibration set too when `items`; and the set's root."""
    root, chosen = tmp_path / "pack", tmp_path / "pack" / "sets" / "dev"
    chosen.mkdir(parents=True)
    (chosen / "pack.yaml").write_text(dump({"pack": "p", "set": "dev"}))
    scoring = root / pub.SCORING / "dev"
    (scoring / "calibration").mkdir(parents=True)
    (scoring / "register.yaml").write_text(REGISTER)
    if items:
        (scoring / "calibration" / "items.jsonl").write_text("")
        (scoring / "calibration" / "keys.jsonl").write_text("")
    sha = hashlib.sha256(REGISTER.encode()).hexdigest() if pin == "match" else pin
    sets = {"sets": {"dev": {"register_sha256": sha}}} if sha else {}
    (root / "index.yaml").write_text(dump({"name": "p", **sets}))
    return root, chosen


def test_a_published_register_is_used_only_as_the_register_its_index_pins(tmp_path):
    root, chosen = a_pack(tmp_path / "a")
    found = pub.published(root, chosen)
    assert found.register == root / "scoring" / "dev" / "register.yaml" and found.problems == []
    root, chosen = a_pack(tmp_path / "b", pin="0" * 64)
    found = pub.published(root, chosen)
    assert found.register is None and "the index pins " + "0" * 64 in found.problems[0]
    root, chosen = a_pack(tmp_path / "c", pin=None)
    found = pub.published(root, chosen)
    assert found.register is None and "pins no register for set dev" in found.problems[0]


def test_a_missing_calibration_set_is_said_and_a_published_one_is_found(tmp_path):
    root, chosen = a_pack(tmp_path / "a")
    found = pub.published(root, chosen)
    assert found.items is None and any("publishes no calibration set" in n for n in found.notes)
    root, chosen = a_pack(tmp_path / "b", items=True)
    found = pub.published(root, chosen)
    assert found.items == root / "scoring" / "dev" / "calibration" / "items.jsonl"
    assert found.keys == found.items.with_name("keys.jsonl")


def test_a_set_that_publishes_nothing_gives_nothing_and_the_command_line_always_wins(tmp_path):
    root, chosen = a_pack(tmp_path / "a", items=True)
    (root / "scoring" / "dev" / "register.yaml").unlink()
    found = pub.published(root, chosen)
    assert found.register is None and found.problems == [] and any("publishes none" in n for n in found.notes)

    class Args:
        pack, set, register, items = root, chosen, Path("given.yaml"), None

    notes, problems = pub.defaults(Args, items="items")
    assert Args.register == Path("given.yaml") and Args.items == found.items and problems == []
    assert notes[0] == "register: given.yaml, as given"


def test_batch_refuses_a_published_register_its_index_does_not_pin_before_any_model(tmp_path, capsys):
    root, chosen = a_pack(tmp_path, pin="0" * 64)
    common = ["batch", "--pack", str(root), "--set", str(chosen), "--out", str(tmp_path / "out")]
    common += ["--profile", "p", "--region", "r", "--agent-model", "a", "--simulator-model", "s"]
    assert main(common) == 1
    assert "the index pins" in json.loads(capsys.readouterr().out)["invalid"][0]
    assert not (tmp_path / "out").exists()


def test_calibrate_takes_the_published_calibration_set_or_says_it_has_none(tmp_path, capsys):
    root, chosen = a_pack(tmp_path)
    common = ["calibrate", "--pack", str(root), "--profile", "p", "--region", "r"]
    assert main(common) == 1
    assert "give --items, or a --set" in json.loads(capsys.readouterr().out)["invalid"][0]
    assert main([*common, "--set", str(chosen)]) == 1
    printed = json.loads(capsys.readouterr().out)["invalid"]
    assert any("publishes no calibration set" in line for line in printed)


def test_an_unscored_batch_leaves_the_published_material_unused(tmp_path, capsys, monkeypatch):
    from workflow_kernel.adapters import bedrock

    class Reached(Exception):
        """The batch went past the published material, to its models."""

    def no_model(*args, **kwargs):
        raise Reached

    monkeypatch.setattr(bedrock.BedrockModel, "from_profile", staticmethod(no_model))
    root, chosen = a_pack(tmp_path, pin="0" * 64)  # a published register that refuses by default
    common = ["batch", "--pack", str(root), "--set", str(chosen), "--out", str(tmp_path / "out")]
    common += ["--profile", "p", "--region", "r", "--agent-model", "a", "--simulator-model", "s"]
    assert main(common) == 1 and "the index pins" in capsys.readouterr().out
    with pytest.raises(Reached):  # unused: the batch goes on to its models
        main([*common, "--without-published"])


def test_score_refuses_a_register_the_batch_does_not_pin_before_any_model(tmp_path, capsys, monkeypatch):
    from workflow_kernel.adapters import bedrock

    def no_model(*args, **kwargs):
        raise AssertionError("no model before the register is the batch's own")

    monkeypatch.setattr(bedrock.BedrockModel, "from_profile", staticmethod(no_model))
    root, chosen = a_pack(tmp_path)
    sha = hashlib.sha256(REGISTER.encode()).hexdigest()
    for pinned, said in (("0" * 64, "the batch pins " + "0" * 64), (None, "the batch pins no register")):
        batch = tmp_path / f"batch-{pinned is None}"
        batch.mkdir()
        hashes = {"register": pinned} if pinned else {}
        (batch / "manifest.json").write_text(json.dumps({"hashes": hashes}))
        common = ["score", "--batch", str(batch), "--out", str(tmp_path / "out"), "--pack", str(root)]
        common += ["--set", str(chosen), "--profile", "p", "--region", "r"]
        assert main(common) == 1
        refused = json.loads(capsys.readouterr().out)["refused"]
        assert refused.startswith(said) and refused.endswith(sha)  # the published register, refused for this batch


def test_calibrate_says_it_took_the_published_calibration_set(tmp_path, capsys, monkeypatch):
    from placeholder_pack import index_over
    from registers import DEFINITIONS, items_file, replay

    import workflow_kernel.evaluation.batch as batches
    from workflow_kernel.adapters import bedrock
    from workflow_kernel.adapters.scripted import Scripted
    from workflow_kernel.evaluation import requests as asks

    class Model(Scripted):
        def parameters(self):
            return {"model": "m"}

    monkeypatch.setattr(bedrock.BedrockModel, "from_profile", staticmethod(lambda *a, **k: Model([])))
    monkeypatch.setattr(batches, "calibrate_tasks", lambda items, *a, **k: ({}, {"seen": len(items)}))
    root = index_over(tmp_path / "pack")
    chosen = root / "sets" / "dev"
    chosen.mkdir(parents=True)
    (chosen / "pack.yaml").write_text(dump({"pack": "p", "set": "dev"}))
    folder = root / pub.SCORING / "dev" / "calibration"
    folder.mkdir(parents=True)
    items_file(folder / "items.jsonl", [replay(asks.support("c1 (x), established: i", DEFINITIONS), "supported")])
    assert main(["calibrate", "--pack", str(root), "--set", str(chosen), "--profile", "p", "--region", "r"]) == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed["calibration"] == {"seen": 1}
    assert printed["published"] == [
        f"calibration items: the pack's published calibration set for set dev ({folder / 'items.jsonl'})"
    ]
