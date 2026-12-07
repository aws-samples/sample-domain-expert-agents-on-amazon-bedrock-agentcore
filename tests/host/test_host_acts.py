"""The host's act loop (host design §1, §3, §10): one member act per call on the case its payload names, by the
verified member only, applied and followed by the agent's turn it opens; read views append nothing."""

import sys
import threading
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "clauses"))

from helpers import FixtureTarget, MemoryStore, TickingClock, method_files, packaged  # noqa: E402

from workflow_kernel.adapters.scripted import Scripted, say  # noqa: E402
from workflow_kernel.host.acts import ACTS, OPENERS, Host, act, admits  # noqa: E402
from workflow_kernel.host.identity import Identity  # noqa: E402
from workflow_kernel.kernel.engine import Engine  # noqa: E402
from workflow_kernel.kernel.folders import MemoryFolder  # noqa: E402

CASE_A, CASE_B = f"case-{uuid.uuid4()}", f"case-{uuid.uuid4()}"


def on(case, payload):
    """The act's payload naming its case, as every act's does; a payload that is no object is left as it is."""
    return {**payload, "case": case} if isinstance(payload, dict) else payload


ADMIN = Identity("sub-1", "u1", frozenset({OPENERS}))
MEMBER = Identity("sub-2", "u2", frozenset())
STRANGER = Identity("sub-3", "u3", frozenset())


def host(replies=("noted",), stores=None):
    stores = stores if stores is not None else {}
    agent = Scripted([say(text) for text in replies] * 10)
    built = Host(
        lambda case: stores.setdefault(case, MemoryStore()),
        clock=TickingClock(),
        agent=lambda: agent,
        targets=lambda: {"s": FixtureTarget(), "k": packaged()},
        library={"m": MemoryFolder(method_files())},
    )
    return built, stores, agent


def opened(h, case=None):
    case = case or CASE_A
    assert h.handle(ADMIN, on(case, {"act": "open", "methods": ["m"]}))["ok"]
    assert h.handle(ADMIN, on(case, {"act": "bind", "member": "u1", "role": "user"}))["ok"]
    assert h.handle(ADMIN, on(case, {"act": "bind", "member": "u2", "role": "r"}))["ok"]
    return h


def test_only_a_case_opener_opens_a_case_and_becomes_its_admin():
    h, stores, _ = host()
    refused = h.handle(MEMBER, on(CASE_A, {"act": "open"}))
    assert not refused["ok"] and OPENERS in refused["reasons"][0]
    assert CASE_A not in stores  # refused before the case is even read
    done = h.handle(ADMIN, on(CASE_A, {"act": "open", "methods": ["m"]}))
    assert done["ok"] and [e["kind"] for e in done["events"]][:2] == ["case.opened", "method.joined"]
    assert done["events"][0]["data"] == {"admin": "u1"}
    again = h.handle(ADMIN, on(CASE_A, {"act": "open"}))
    assert not again["ok"] and again["reasons"] == ["the case is already open"]


def test_any_other_act_on_an_unknown_case_is_refused_and_appends_nothing():
    h, stores, _ = host()
    for payload in ({"act": "post", "text": "hello"}, {"act": "read"}, {"act": "events"}):
        out = h.handle(ADMIN, on(CASE_B, payload))
        assert not out["ok"] and out["reasons"] == ["no such case"], payload
    assert list(stores[CASE_B].lines()) == []


def test_a_member_not_bound_in_the_case_is_refused_every_act():
    h = opened(host()[0])
    for payload in (
        {"act": "post", "text": "hi"},
        {"act": "read"},
        {"act": "events"},
        {"act": "confirm", "stage": "m.a"},
    ):
        out = h.handle(STRANGER, on(CASE_A, payload))
        assert not out["ok"] and out["reasons"] == ["the member is not bound in the case"], payload


def test_a_bound_members_post_opens_the_agents_turn_and_returns_its_events_and_reply():
    h, _, agent = host(replies=("thank you, u2",))
    opened(h)
    out = h.handle(MEMBER, on(CASE_A, {"act": "post", "text": "d is p"}))
    assert out["ok"] and out["reply"] == "thank you, u2"
    posted, reply = out["events"][0], out["events"][-1]
    assert posted["data"] == {"message": posted["data"]["message"], "member": "u2", "text": "d is p"}
    assert reply["data"].get("agent") == "yes" and out["head"] == reply["seq"]
    assert "speaking: u2 (r)" in agent.requests[-1].messages[-1].text


def test_no_payload_names_the_acting_member():
    h = opened(host()[0])
    out = h.handle(MEMBER, on(CASE_A, {"act": "post", "text": "hi", "member": "u1"}))
    assert out["events"][0]["data"]["member"] == "u2"  # the verified member, never one the payload names


def test_only_the_admin_binds_and_a_payload_is_one_known_act():
    h = opened(host()[0])
    out = h.handle(MEMBER, on(CASE_A, {"act": "bind", "member": "u2", "role": "user"}))
    assert not out["ok"] and any("G1" in r or "admin" in r for r in out["reasons"])
    for payload in ("post", ["post"], {"act": "delete"}, {}):
        bad = h.handle(MEMBER, on(CASE_A, payload))
        assert not bad["ok"] and all(a in bad["reasons"][0] for a in ACTS)


def test_read_and_events_append_nothing_and_events_resume_without_gaps():
    h, stores, _ = host()
    opened(h)
    h.handle(MEMBER, on(CASE_A, {"act": "post", "text": "d is p"}))
    lines = len(list(stores[CASE_A].lines()))
    view = h.handle(MEMBER, on(CASE_A, {"act": "read"}))
    assert view["ok"] and "m.a" in view["view"]
    every = h.handle(MEMBER, on(CASE_A, {"act": "events"}))["events"]
    later = h.handle(MEMBER, on(CASE_A, {"act": "events", "since": 3}))["events"]
    assert [e["seq"] for e in every] == list(range(1, lines + 1)) and later == every[3:]
    assert len(list(stores[CASE_A].lines())) == lines


def test_a_resumed_case_whose_journal_fails_its_audit_refuses_every_act():
    h, stores, _ = host()
    opened(h)
    lines = list(stores[CASE_A].lines())
    stores[CASE_A]._lines[1] = lines[1].replace(b'"m"', b'"n"')  # a changed line: the chain breaks (G8)
    fresh = host(stores=stores)[0]  # a new process: the case is audited on its first load
    out = fresh.handle(MEMBER, on(CASE_A, {"act": "post", "text": "hi"}))
    assert not out["ok"] and any("audit" in r and "G8" in r for r in out["reasons"])
    assert len(list(stores[CASE_A].lines())) == len(lines)


def test_an_answer_opens_a_turn_and_a_decline_carries_its_reason():
    engine = Engine(MemoryStore(), TickingClock(), targets={"s": FixtureTarget(), "k": packaged()})
    agent = Scripted([say("ok")] * 10)
    assert act(engine, agent, "u1", {"act": "open", "methods": ["m"]}, library={"m": MemoryFolder(method_files())}).ok
    done = act(engine, agent, "u1", {"act": "decline", "stage": "m.a", "reason": "not yet"})
    assert not done.ok and done.turn is None  # nothing is presented: refused, and no turn
    assert act(engine, agent, "u1", {"act": "join", "method": "z"}, library={}).reasons == ("no such method to join",)


def test_the_case_gate_admits_the_admin_and_bound_members_only():
    engine = Engine(MemoryStore(), TickingClock())
    assert admits(engine, "u1", "open") is None and admits(engine, "u1", "post") == "no such case"
    engine.open_case("u1")
    assert (
        admits(engine, "u1", "join") is None and admits(engine, "u2", "post") == "the member is not bound in the case"
    )
    assert admits(engine, "u1", "open") == "the case is already open"


def test_one_writer_per_case_at_a_time():
    h, stores, _ = host()
    opened(h)
    inside, overlap = [], []

    original = h._engine

    def engine(case_id):
        found = original(case_id)
        inside.append(1)
        if len(inside) > 1:
            overlap.append(1)
        threading.Event().wait(0.05)
        inside.pop()
        return found

    h._engine = engine
    threads = [
        threading.Thread(target=h.handle, args=(MEMBER, on(CASE_A, {"act": "post", "text": f"t{i}"}))) for i in range(3)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert overlap == []  # each call loaded and acted on the case alone
    posts = [line for line in stores[CASE_A].lines() if b'"member":"u2"' in line or b'"member": "u2"' in line]
    assert len(posts) >= 3
