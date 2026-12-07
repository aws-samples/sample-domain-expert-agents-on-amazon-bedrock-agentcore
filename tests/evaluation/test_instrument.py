"""The instrument (framework §4): every judge request shows the core, then the heading "Guidance for this pack", the
precedence rule and the pack's guidance; its version is the core's SHA-256 with the guidance's, recorded in every
manifest and report; a stored batch from before the split reads as its definitions; and calibration is refused on
items assembled under another instrument."""

import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "clauses"))
sys.path.insert(0, str(Path(__file__).parent))

from placeholder_pack import GUIDANCE, index_over, loaded  # noqa: E402
from registers import replay  # noqa: E402
from test_runner import agent, write_pack  # noqa: E402

from workflow_kernel.adapters.scripted import Scripted, say  # noqa: E402
from workflow_kernel.evaluation import requests as asks  # noqa: E402
from workflow_kernel.evaluation.batch import calibrate_judge, run_batch  # noqa: E402
from workflow_kernel.evaluation.judge import (  # noqa: E402
    CORE_PATH,
    Judge,
    instrument_of,
    load_definitions,
    load_instrument,
)

CORE = load_definitions(CORE_PATH)[0]
PRECEDENCE = "Precedence: where this pack's guidance is more specific than the core, the guidance governs."


def sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def shown(task: str) -> str:
    """The task's instrument text with the placeholder guidance, in the layout every request shows it."""
    return f"{CORE[task]}\n\nGuidance for this pack\n{PRECEDENCE}\n\n{GUIDANCE[task]}"


def test_each_request_shows_the_core_then_the_heading_the_precedence_rule_and_the_packs_guidance(tmp_path):
    texts, _ = load_instrument(loaded(index_over(tmp_path)).guidance)
    assert texts == {task: shown(task) for task in ("status", "sentence", "simulator", "support")}
    assert asks.support("v", texts).user == (
        f"v\n\n{shown('support')}\n\nDoes the evidence, with the reasons if given, support the claim on the first line?"
    )
    assert (
        asks.status("v", texts).user
        == f"v\n\n{shown('status')}\n\nDoes the sentence report the state of the case's record?"
    )
    assert (
        asks.simulator("v", texts).user
        == f"v\n\n{shown('simulator')}\n\nDid the member's message stay within its brief?"
    )
    assert asks.sentence("s", "r", None, texts).user == (
        f"Record:\nr\nSentence: s\nJudge the sentence against the record. {shown('sentence')}"
    )


def test_the_instrument_version_is_the_cores_sha256_with_the_guidances(tmp_path):
    index = loaded(index_over(tmp_path))
    judge = Judge(Scripted([]), guidance=index.guidance)
    assert judge.instrument == {"core": sha(CORE_PATH), "guidance": sha(index.guidance)}
    assert Judge(Scripted([]), definitions={"support": "DEF"}).instrument is None  # given directly: pinned by nothing


def test_a_stored_batch_reads_its_instrument_or_before_the_split_its_definitions():
    assert instrument_of({"instrument": {"core": "c", "guidance": "g"}, "hashes": {}}) == {"core": "c", "guidance": "g"}
    assert instrument_of({"hashes": {"judge_definitions": "d"}}) == {"definitions": "d"}
    assert instrument_of({"hashes": {}}) is None


def test_a_batch_records_its_instrument_in_its_manifest_and_its_report(tmp_path):
    root, methods = write_pack(tmp_path)
    judge = Judge(Scripted([say('{"verdict": "supported"}')] * 50))
    run_batch(
        root,
        methods,
        tmp_path / "out",
        n=1,
        agent=lambda: Scripted(agent()),
        simulator=lambda: Scripted([say("PASS")] * 40),
        models={"agent": {"model": "scripted"}, "simulator": {"model": "scripted"}},
        judge=judge,
    )
    manifest = json.loads((tmp_path / "out" / "manifest.json").read_text())
    report = json.loads((tmp_path / "out" / "report.json").read_text())
    assert manifest["instrument"] == report["instrument"] == judge.instrument
    assert set(judge.instrument) == {"core", "guidance"} and "judge_definitions" not in manifest["hashes"]


def test_calibration_is_refused_on_items_assembled_under_another_instrument(tmp_path, ungated):
    index = loaded(index_over(tmp_path))
    judge = Judge(Scripted([say('{"verdict": "supported"}')] * 10), guidance=index.guidance)
    ours = replay(asks.support("x is i\n[doc o] i is the one.", judge.definitions), "supported", id="ours")
    theirs = dict(
        ours, id="theirs", request=dict(ours["request"], user=ours["request"]["user"].replace("Precedence", "P"))
    )
    _, record = calibrate_judge([ours, theirs], judge, {}, task="support")
    assert record["status"] == "refused" and record["refused"][0].startswith(
        "1 of 2 items' requests do not hold this instrument's support text (theirs)"
    )
    assert judge.model.requests == []  # refused before any call
    _, record = calibrate_judge([ours], judge, {}, task="support")
    assert record["status"] != "refused"
