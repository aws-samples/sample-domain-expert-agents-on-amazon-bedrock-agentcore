"""The host's systems, bound through the pack (host/app.py `bound`, host/acts.py `replay`): the pack's packaged material
and its fixtures, loaded through the pack's index by pinned hash as the evaluation loads them; fresh targets for every
act, brought to the case's state by replaying its recorded calls; and a pack that does not match its pins stops the
host before it serves."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "clauses"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import fixture_pack  # noqa: E402
from helpers import MemoryStore, TickingClock, op  # noqa: E402

from workflow_kernel.adapters.scripted import Scripted, call, say  # noqa: E402
from workflow_kernel.host import app as host_app  # noqa: E402
from workflow_kernel.host.acts import OPENERS, Host  # noqa: E402
from workflow_kernel.host.identity import Identity  # noqa: E402
from workflow_kernel.packs import targets  # noqa: E402

CASE = "case-00000000-0000-4000-8000-0000000000aa"
U1 = Identity("sub-u1", "u1", frozenset({OPENERS}))
U2 = Identity("sub-u2", "u2", frozenset())


def settings(pack, chosen, methods, **more):
    return host_app.Settings(
        region="eu-central-1",
        pool_id="eu-central-1_EXAMPLE",
        client_id="client",
        case_table="cases",
        directory_table="directory",
        bucket="lines",
        key="key",
        model="provider.model-v1",
        methods=methods,
        pack=pack,
        set=chosen,
        **more,
    )


class Turns:
    """The agent, one script a turn, in order."""

    def __init__(self):
        self.scripts: list = []

    def __call__(self):
        return Scripted(self.scripts.pop(0) if self.scripts else [say("noted")])


def served(tmp_path, found=("i",)):
    pack, chosen, methods = fixture_pack.make(tmp_path, found=found)
    loaded = host_app.bound(settings(pack, chosen, methods))
    stores, turns = {}, Turns()
    host = Host(
        lambda case: stores.setdefault(case, MemoryStore()),
        clock=TickingClock(),
        agent=turns,
        targets=lambda: targets(loaded),
        library=host_app.library(methods),
        replayed=frozenset(loaded.fixtures),
    )
    return host, turns, stores


def events(stores):
    return [json.loads(line) for line in stores[CASE].lines()]


def messages_by(stores, member):
    return [
        e["data"]["message"]
        for e in events(stores)
        if e["kind"] == "message.posted" and e["data"].get("member") == member
    ]


def act(host, who, **payload):
    answer = host.handle(who, {**payload, "case": CASE})
    assert answer["ok"], answer["reasons"]
    return answer


def opened(host, turns, stores):
    act(host, U1, act="open", methods=["m"])
    act(host, U1, act="bind", member="u1", role="user")
    act(host, U1, act="bind", member="u2", role="r")
    act(host, U2, act="post", text="p")
    turns.scripts.append(
        [
            call(("focus", {"stage": "m.a"})),
            call((op("get", integration="k"), {"path": ["items"]})),  # the packaged material, bound from the pack
            lambda request: call(
                (
                    "establish",
                    {
                        "expectation": "m.a.x",
                        "state": "established",
                        "value": ["i"],
                        "reasons": "…",
                        "evidence": [{"message": messages_by(stores, "u1")[-1]}],
                    },
                )
            ),
            lambda request: call(
                (
                    "establish",
                    {
                        "expectation": "m.a.d",
                        "state": "established",
                        "value": "p",
                        "evidence": [{"message": messages_by(stores, "u2")[-1]}],
                    },
                )
            ),
            call(("complete", {})),
            say("a is ready for you to confirm"),
        ]
    )
    act(host, U1, act="post", text="Please settle x.")
    act(host, U1, act="confirm", stage="m.a")


def recorded(stores):
    return [e["data"] for e in events(stores) if e["kind"] == "call.recorded"]


def test_a_case_gets_past_its_first_stage_on_the_packs_packaged_material(tmp_path):
    host, turns, stores = served(tmp_path)
    opened(host, turns, stores)
    (get,) = recorded(stores)
    assert (get["integration"], get["operation"], get["target"]) == ("k", "get", "packaged-material")
    assert any(e["kind"] == "stage.confirmed" and e["data"]["stage"] == "m.a" for e in events(stores))
    assert act(host, U1, act="read")["view"].count("m.b") >= 1


def test_an_act_on_a_fixture_system_is_held_for_its_approver_and_runs_once_approved_its_state_carried(tmp_path):
    host, turns, stores = served(tmp_path)
    opened(host, turns, stores)
    refs = []
    for _ in range(2):  # two changes, each in an act of its own, each with fresh targets
        turns.scripts.append([call((op("change"), {"to": "h"})), say("held for r")])
        act(host, U1, act="post", text="Change it.")
        (held,) = [e for e in events(stores) if e["kind"] == "call.held"][-1:]
        assert not any(
            e["kind"] == "call.recorded" and e["data"].get("operation") == "change" and e["seq"] > held["seq"]
            for e in events(stores)
        )
        act(host, U2, act="approve", call=held["data"]["call"])
        refs.append([d for d in recorded(stores) if d["operation"] == "change"][-1]["response"]["ref"])
    assert refs == ["c1", "c2"]  # the second act's fresh target was given the first change: the case's state


def change_then_find(host, turns, stores, hosts=None):
    """A change (held, approved) then a find, each act served by the next of `hosts` if given: as many sessions."""
    serving = iter(hosts or [host] * 3)
    turns.scripts.append([call((op("change"), {"to": "h"})), say("held for r")])
    act(next(serving), U1, act="post", text="Change it.")
    held = [e for e in events(stores) if e["kind"] == "call.held"][-1]
    act(next(serving), U2, act="approve", call=held["data"]["call"])
    turns.scripts.append([call((op("find"), {"q": "i"})), say("found")])
    act(next(serving), U1, act="post", text="Find i.")
    return [(d["operation"], d["response"]) for d in recorded(stores) if d["integration"] == "s"]


def test_two_sessions_of_one_case_each_in_a_fresh_host_hold_the_state_of_one_continuous_run(tmp_path):
    host, turns, stores = served(tmp_path / "continuous")
    opened(host, turns, stores)
    continuous = change_then_find(host, turns, stores)
    first, turns2, stores2 = served(tmp_path / "sessions")
    opened(first, turns2, stores2)
    fresh = []
    for _ in range(3):  # every act in a host of its own, over the one case's store: a new session, a new process
        again, _, _ = served(tmp_path / f"session-{len(fresh)}")
        again.stores, again.agent = first.stores, turns2
        fresh.append(again)
    assert change_then_find(first, turns2, stores2, hosts=fresh) == continuous
    assert continuous == [("change", {"ref": "c1"}), ("find", {"found": ["i"], "changes": 1})]


def test_a_tampered_fixture_data_file_that_changes_a_replayed_response_refuses_the_act(tmp_path):
    host, turns, stores = served(tmp_path, found=("i",))
    opened(host, turns, stores)
    change_then_find(host, turns, stores)
    pack, chosen, methods = tmp_path / "pack", tmp_path / "pack" / "sets" / "dev", tmp_path / "pack" / "methods"
    (chosen / "s.yaml").write_text("found: [z]\n", encoding="utf-8")  # the set's data, changed after the record
    tampered = host_app.bound(settings(pack, chosen, methods))
    host.targets = lambda: targets(tampered)
    answer = host.handle(U1, {"act": "post", "text": "again", "case": CASE})
    assert answer["ok"] is False and "s answers otherwise than the case's record holds" in answer["reasons"][0]


def test_a_part_that_does_not_match_its_pin_stops_the_host_before_it_serves(tmp_path):
    pack, chosen, methods = fixture_pack.make(tmp_path)
    (pack / "systems" / "s.py").write_text(fixture_pack.CODE + "\n# changed\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="systems/s.py has hash"):
        host_app.build(settings(pack, chosen, methods))
    with pytest.raises(SystemExit, match="not the pack's methods"):
        fresh, chosen2, _ = fixture_pack.make(tmp_path / "fresh")
        host_app.build(settings(fresh, chosen2, tmp_path / "elsewhere"))


def test_the_pack_and_the_set_are_settings_the_host_needs():
    env = {name: "x" for name in host_app.REQUIRED}
    assert {"WORKFLOW_KERNEL_PACK", "WORKFLOW_KERNEL_SET"} <= set(host_app.REQUIRED)
    for name in ("WORKFLOW_KERNEL_PACK", "WORKFLOW_KERNEL_SET"):
        with pytest.raises(SystemExit, match=name):
            host_app.Settings.from_environment({k: v for k, v in env.items() if k != name})


def test_a_system_not_among_the_fixtures_is_never_replayed(tmp_path):
    """Packaged material is read only, and a real target holds its own state: neither is replayed, so a recorded call
    to one does not need it bound to replay the case."""
    host, turns, stores = served(tmp_path)
    opened(host, turns, stores)  # its record holds a call to k, the packaged material
    fixtures_only = host_app.bound(
        settings(tmp_path / "pack", tmp_path / "pack" / "sets" / "dev", tmp_path / "pack" / "methods")
    )
    host.targets = lambda: {name: t for name, t in targets(fixtures_only).items() if name == "s"}
    assert host.handle(U1, {"act": "post", "text": "still here", "case": CASE})["ok"]


def test_the_built_host_binds_the_packs_systems_and_replays_its_fixtures_alone(tmp_path):
    pack, chosen, methods = fixture_pack.make(tmp_path)
    host, _ = host_app.build(settings(pack, chosen, methods))
    assert set(host.targets()) == {"k", "s"} and host.replayed == frozenset({"s"})
    assert host.targets()["s"] is not host.targets()["s"]  # fresh for every act
