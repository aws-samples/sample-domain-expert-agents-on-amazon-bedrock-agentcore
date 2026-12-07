"""One member act on one case, and the agent's turn it opens (host design §1, §8, §10; specification §1.5).

`act` is the one turn loop: the service host calls it for each invocation, and the evaluation runner calls it in
process for each scheduled member act, so runs exercise the host's path. `Host` adds what a service needs around it:
the case named by each act's payload, the acting member from a verified identity, the case lock, the act's
wall-clock cap, and the read views.

The cap. AgentCore Runtime cuts a synchronous request at 15 minutes, a limit that cannot be raised. The host caps each
act, the member's act and the agent's turn together, at ACT_CAP seconds (12 minutes unless configured, and refused at
ACT_CAP_LIMIT, 13 minutes, or more). No agent step starts with less than STEP_FLOOR seconds left, and each model call's
timeout, each retry's too, is bounded by what remains (ActCap, the kernel's agent middleware, given the cap in the turn's
context). An act that reaches its cap stops between steps: the events it committed stand, each one valid, its answer
names the cap, and the next act carries on.

A streamed act (host/stream.py) keeps the same cap, under the platform's 60-minute limit on a stream. It runs with a
live sink: the agent's text deltas and each step's end go to the sink as they happen, and once the caller has gone
the sink raises Disconnected, at the next delta, before the next step or as a step ends. The act then stops as a cut
act does: the events it committed stand, each one whole, and the case lock is released as the act unwinds.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from ..adapters.dynamodb import Conflict
from ..kernel.agent.agent import as_chat_agent
from ..kernel.agent.agent import capped as under_cap
from ..kernel.agent.context import Cap
from ..kernel.agent.rules import ActCap as ActCap  # the act's cap on each model call (the kernel's agent middleware)
from ..kernel.audit import audit
from ..kernel.engine import Engine, Outcome, refused
from ..kernel.envelope import render_map, render_state
from ..kernel.folders import Folder
from ..kernel.journal import normalise
from ..kernel.ports import CallFailed, Clock, Model, Store, Target
from ..kernel.stages import progress
from ..kernel.turns import TurnResult, run_turn

if TYPE_CHECKING:  # the identity module needs the host extra (PyJWT); the act loop does not
    from .identity import Identity

log = logging.getLogger("workflow_kernel.host")
#: Each act's cap, in seconds, by default: well inside the platform's 15-minute limit on a synchronous request.
ACT_CAP = 720.0
#: A cap at or above this is refused: 13 minutes, leaving two for the platform and the answer.
ACT_CAP_LIMIT = 780.0
#: No agent step starts with less than this left: one model step, its thinking included, can take tens of seconds.
STEP_FLOOR = 60.0
NO_CASE = 'the act names no case: "case": "case-<uuid>"'

#: The acts a member may send, and those that open the agent's turn (§1.5).
ACTS = ("open", "join", "bind", "unbind", "post", "bring", "confirm", "decline", "approve", "refuse", "read", "events")
TURNING = ("post", "bring", "confirm", "decline", "approve", "refuse")
#: The group whose members may open a case; the opener becomes its admin (§1.1).
OPENERS = "case-openers"
#: Every act's payload names its case: "case-" and a UUID (host design 1). The session never does: the platform pins a
#: session to the user who first used it, so each member reaches a case through a session of their own.
CASE = re.compile(r"^case-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


def case_of(payload: Any) -> str | None:
    """The case the payload names, if it names one by the pattern; None otherwise."""
    case = payload.get("case") if isinstance(payload, dict) else None
    return case if isinstance(case, str) and CASE.match(case) else None


@dataclass
class Done:
    """An act's outcome: whether it was applied, every reason if not, the events it appended, and the agent's turn."""

    ok: bool
    reasons: tuple[str, ...] = ()
    events: list[dict] = field(default_factory=list)
    turn: TurnResult | None = None
    #: The journal's head once the act was applied, before the turn: what the turn itself appended is after it.
    applied: int = 0
    #: The act's own first event, if it appended any (an answer's turn shows it).
    opening: Any = None
    #: Whether the agent's turn was cut at the act's cap (its reason is among the reasons).
    cut: bool = False

    def response(self, head: int) -> dict:
        out: dict[str, Any] = {"ok": self.ok, "reasons": list(self.reasons), "events": self.events, "head": head}
        if self.turn is not None:
            out["reply"] = self.turn.reply
        if self.cut:
            out["cut"] = True
        return out


class ActCapReached(Exception):
    """The act's cap leaves too little time for another agent step, or ran out during one."""


class Disconnected(Exception):
    """The caller of a streamed act has gone: the act stops where it is, as a cut act."""


def disconnect_reason() -> str:
    return "the caller disconnected; the events the act committed stand, and the next act carries on"


def capped(
    agent: Model, deadline: float, clock: Callable[[], float], floor: float = STEP_FLOOR, check: Callable | None = None
) -> Any:
    """The agent for one act: its turn under the act's cap (no step starts below the floor, each model call bounded by
    what is left; ActCap) and its caller's check (a streamed act's, which raises Disconnected once the caller has gone).
    What the cap and the check raise passes every layer unchanged."""
    cap = Cap(deadline, clock, floor, ActCapReached)
    return under_cap(as_chat_agent(agent), cap, check, (ActCapReached, Disconnected))


def cap_reason(seconds: float) -> str:
    return f"the act reached its {seconds:.0f}-second cap; the events it committed stand, and the next act carries on"


def _text(payload: dict, key: str) -> str | None:
    value = payload.get(key)
    return value if isinstance(value, str) and value.strip() else None


def admits(engine: Engine, member: str, kind: str) -> str | None:
    """Why the case refuses the member's act, if it does (host design §3): `open` only on a case not yet open, any
    other act only on an open case and only by its admin or a member bound to a role in it."""
    admin = engine.case.admin()
    if kind == "open":
        return "the case is already open" if admin is not None else None
    if admin is None:
        return "no such case"
    if member != admin and not engine.case.roles_of(member):
        return "the member is not bound in the case"
    return None


def apply(engine: Engine, member: str, payload: dict, library: Mapping[str, Folder]) -> tuple[Outcome, dict]:
    """The member's act on the case, without the agent's turn: its outcome, and what opens the turn (run_turn's
    message, document or answer), empty when the act opens none."""
    kind = payload.get("act")
    reason = _text(payload, "reason")
    if kind == "open":
        outcome = engine.open_case(member)
        for name in payload.get("methods", []) if outcome.ok else []:
            folder = library.get(name)
            joined = engine.join(member, folder) if folder is not None else refused(f"no method {name!r} to join")
            outcome = Outcome(
                outcome.ok and joined.ok, outcome.reasons + joined.reasons, None, outcome.events + joined.events
            )
        return outcome, {}
    if kind == "join":
        folder = library.get(str(payload.get("method")))
        return (engine.join(member, folder) if folder is not None else refused("no such method to join")), {}
    if kind in ("bind", "unbind"):
        target, role = _text(payload, "member"), _text(payload, "role")
        if target is None or role is None:
            return refused(f"{kind} names a member and a role"), {}
        return (engine.bind if kind == "bind" else engine.unbind)(member, target, role), {}
    if kind == "post":
        text = _text(payload, "text")
        if text is None:
            return refused("post has text"), {}
        outcome = engine.post(member, text)
        return outcome, ({"message_id": outcome.value} if outcome.ok else {})
    if kind == "bring":
        name, text = _text(payload, "document"), payload.get("text")
        if name is None or not isinstance(text, str):
            return refused("bring names a document and gives its text"), {}
        outcome = engine.add_document(member, name, text)
        return outcome, ({"document": name} if outcome.ok else {})
    if kind in ("confirm", "decline"):
        stage = str(payload.get("stage", ""))
        outcome = engine.confirm(member, stage) if kind == "confirm" else engine.decline(member, stage, reason=reason)
        return outcome, ({"answer": outcome.events[0].seq} if outcome.ok else {})
    if kind in ("approve", "refuse"):
        call = str(payload.get("call", ""))
        outcome = engine.approve(member, call) if kind == "approve" else engine.refuse(member, call, reason=reason)
        return outcome, ({"answer": outcome.events[0].seq} if outcome.events else {})
    return refused(f"no act {kind!r}; the acts are {', '.join(ACTS)}"), {}


def act(
    engine: Engine,
    agent: Model,
    member: str,
    payload: dict,
    *,
    library: Mapping[str, Folder] | None = None,
    cap: int = 20,
    observer: Callable[[dict], None] | None = None,
    on_truncation: str = "end",
    deadline: float | None = None,
    clock: Callable[[], float] = time.monotonic,
    act_seconds: float = ACT_CAP,
    check: Callable[[], None] | None = None,
) -> Done:
    """Apply one member act, and run the agent's turn it opens (§1.5): every event the act and the turn appended.
    With a `deadline` (on `clock`), the turn is capped: it stops between steps once too little is left. With `check`
    (a streamed act's), it stops too once its caller has gone (Disconnected)."""
    before = engine.journal.head
    why = admits(engine, member, str(payload.get("act")))
    if why is not None:
        return Done(False, (why,), applied=before)
    outcome, opener = apply(engine, member, payload, library if library is not None else {})
    applied = engine.journal.head
    turn = None
    if opener:
        model = capped(agent, deadline, clock, check=check) if deadline is not None else agent
        try:
            turn = run_turn(engine, model, cap=cap, observer=observer, on_truncation=on_truncation, **opener)
        except (ActCapReached, Disconnected) as stop:  # cut between steps: what the turn committed stands, each whole
            why = disconnect_reason() if isinstance(stop, Disconnected) else cap_reason(act_seconds)
            return Done(
                outcome.ok,
                (*(str(r) for r in outcome.reasons), why),
                events_since(engine, before),
                None,
                applied,
                outcome.events[0] if outcome.events else None,
                cut=True,
            )
    return Done(
        outcome.ok,
        tuple(str(r) for r in outcome.reasons),
        events_since(engine, before),
        turn,
        applied,
        outcome.events[0] if outcome.events else None,
    )


def events_since(engine: Engine, since: int) -> list[dict]:
    """The case's events after `since`, in journal order, without gaps: the same on a repeated call (§6)."""
    return [
        {"seq": e.seq, "kind": e.kind, "at": e.at, "data": e.data} for e in engine.journal.events() if e.seq > since
    ]


def read_view(engine: Engine, member: str, now: str) -> str:
    """A human view of the case as the record holds it (host design §8): the map and the state, appending nothing."""
    return render_map(engine.case) + "\n\n" + render_state(engine.case, speaker=member, message=None, now=now)


class Host:
    """The kernel behind one entrypoint: one member act per call, on the case its payload names, by the verified member,
    one writer per case, each act within its cap."""

    def __init__(
        self,
        stores: Callable[[str], Store],
        *,
        clock: Clock,
        agent: Callable[[], Model],
        targets: Callable[[], Mapping[str, Target]] = dict,
        library: Mapping[str, Folder] | None = None,
        lock: Callable[[str], Any] | None = None,
        cap: int = 20,
        act_seconds: float = ACT_CAP,
        monotonic: Callable[[], float] = time.monotonic,
        replayed: frozenset[str] = frozenset(),
    ):
        if not 0 < act_seconds < ACT_CAP_LIMIT:
            raise ValueError(f"an act's cap is under {ACT_CAP_LIMIT:.0f} s (the platform cuts a request at 900 s)")
        self.stores, self.clock, self.agent, self.targets = stores, clock, agent, targets
        self.act_seconds, self.monotonic = act_seconds, monotonic
        self.library = dict(library or {})
        self.cap = cap
        #: The systems whose targets are in-process fixtures, brought to each case's state by replay (`replay`).
        self.replayed = frozenset(replayed)
        self._locks: dict[str, threading.Lock] = {}
        self._guard = threading.Lock()
        self._case_lock = lock  # across processes (a store's lock item); none in one process
        self._audited: dict[str, int] = {}

    def _lock(self, case_id: str) -> threading.Lock:
        with self._guard:
            return self._locks.setdefault(case_id, threading.Lock())

    def _engine(self, case_id: str) -> tuple[Engine | None, list[str]]:
        store = self.stores(case_id)
        lines = list(store.lines())  # read once: audited, then folded from the same lines
        if lines and self._audited.get(case_id) != len(lines):  # a case resumed: its journal re-checked first (§6)
            findings = audit(lines).findings
            if findings:
                return None, [f"the case's journal fails its audit: {f}" for f in findings]
            self._audited[case_id] = len(lines)
        engine = Engine(_Loaded(store, lines), self.clock, targets=self.targets())
        replayed = replay(engine, self.replayed)  # each fixture brought to the state the case's record gives it
        return (None, replayed) if replayed else (engine, [])

    def handle(self, identity: Identity, payload: Any, live: Any = None) -> dict:
        """One member act on the case the payload names, by the verified member; never one for another member, and
        never on a case taken from anywhere but the payload. With a `live` sink (host/stream.py), the act streams: its
        agent's text and steps go to the sink as they happen, it stops if the sink says its caller has gone, and its
        answer carries each stage's state as the record computes it."""
        started = self.monotonic()  # the act's cap counts from here: the lock's wait is part of the request
        if not isinstance(payload, dict) or payload.get("act") not in ACTS:
            return {"ok": False, "reasons": [f"the payload is one act: {{'act': one of {', '.join(ACTS)}, ...}}"]}
        case_id = case_of(payload)
        if case_id is None:
            return {"ok": False, "reasons": [NO_CASE]}
        kind = payload["act"]
        if kind in ("read", "events"):
            engine, problems = self._engine(case_id)
            if engine is None:
                return {"ok": False, "reasons": problems}
            why = admits(engine, identity.member, kind)
            if why is not None:
                return {"ok": False, "reasons": [why]}
            if kind == "events":
                since = payload.get("since", 0)
                found = events_since(engine, since if isinstance(since, int) else 0)
                return {"ok": True, "events": found, "head": engine.journal.head}
            return {
                "ok": True,
                "view": read_view(engine, identity.member, self.clock.now()),
                "head": engine.journal.head,
            }
        if kind == "open" and OPENERS not in identity.groups:
            return {"ok": False, "reasons": [f"only a member of {OPENERS} may open a case"]}
        try:
            with self._lock(case_id), self._case_lock(case_id) if self._case_lock else _nothing():
                engine, problems = self._engine(case_id)
                if engine is None:
                    return {"ok": False, "reasons": problems}
                head = engine.journal.head
                try:
                    agent = self.agent()
                    done = act(
                        engine,
                        live.agent(agent) if live is not None else agent,
                        identity.member,
                        payload,
                        library=self.library,
                        cap=self.cap,
                        observer=live.observe if live is not None else None,
                        deadline=started + self.act_seconds,
                        clock=self.monotonic,
                        act_seconds=self.act_seconds,
                        check=live.check if live is not None else None,
                    )
                except Conflict as conflict:  # another writer appended first: the lines committed so far are kept
                    self._audited.pop(case_id, None)
                    events = events_since(engine, head)
                    return {"ok": False, "reasons": [str(conflict)], "events": events, "head": head + len(events)}
                self._audited[case_id] = engine.journal.head
        except Conflict as busy:
            return {"ok": False, "reasons": [str(busy)]}
        log.info(
            "act %s on %s by %s: %s, events %s, %.2f s",
            kind,
            case_id,
            identity.member,
            "applied" if done.ok else "refused",
            [e["seq"] for e in done.events],
            self.monotonic() - started,
        )
        answer = done.response(engine.journal.head)
        if live is not None:
            answer["stages"] = stage_states(engine)
        return answer


def replay(engine: Engine, systems: frozenset[str]) -> list[str]:
    """Bring each in-process fixture system the engine binds to the state the case's record gives it, and check it.

    A fixture's response depends only on its data and the sequence of calls made to it (the pack's fixture contract).
    The host binds fresh targets for every act, in whatever process or session serves it, so it replays the case's
    recorded calls to those `systems` into them first, in journal order, each into the system its integration names.
    Each response must be the one recorded; the first that is not, or a call to such a system the host does not bind,
    refuses the act: the system's state would not be the case's. Nothing is appended. A system not among `systems`
    (packaged material, read only; a real target bound later, which holds its own state) is never replayed."""
    for event in engine.journal.events():
        if event.kind != "call.recorded":
            continue
        d = event.data
        joined = engine.case.method(str(d.get("stage", "")).split(".")[0])
        integration = joined.method.integration(str(d.get("integration"))) if joined else None
        system = integration.system if integration is not None else None
        if system not in systems:
            continue
        target = engine.targets.get(system)
        if target is None:
            return [
                f"result {d.get('result')}: the case's record calls {d.get('integration')}, a system this host does not bind"
            ]
        try:
            outcome = {"response": normalise(target.call(str(d.get("operation")), d.get("request")))}
        except CallFailed as failure:
            outcome = {"failed": "yes", "error": str(failure) or "the call failed"}
        recorded = {k: d[k] for k in ("response", "failed", "error") if k in d}
        if outcome != recorded or d.get("target_version") != target.version:
            return [f"result {d.get('result')}: {system} answers otherwise than the case's record holds"]
    return []


def stage_states(engine: Engine) -> dict[str, dict]:
    """Each stage's state as the record computes it (stale among them), and the roles it waits on: §1.4's progress."""
    return {".".join(p.stage): {"state": p.state, "waits_on": list(p.waits_on)} for p in progress(engine.case)}


class _Loaded:
    """A store whose lines were just read: served again without a second read; appends go to the store."""

    def __init__(self, store: Store, lines: list[bytes]):
        self.store, self._lines = store, lines

    def append(self, line: bytes) -> None:
        self.store.append(line)

    def lines(self) -> Iterator[bytes]:
        return iter(self._lines)


class _nothing:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False
