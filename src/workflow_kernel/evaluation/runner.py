"""The runner (framework §2): a pack's schedule played against the kernel, with a live or scripted agent and
simulated members.

A session applies its items in order: joins, bindings, documents and scripted lines. A member is given the text of
each document it brings, from that item on, for the rest of the run; other members see only that it was brought. The
sequence is blocking: an item with a trigger (`after_turn`, or `{after_turn_with: <document>}`) holds it until the
trigger fires, and later items wait. Between items, the speakers in order may say something or pass.

Each member's message starts one agent turn, and so does each document a member brings. After each turn, a
presented stage is put to its confirmer and a held act to its approvers, if they are present. Only a member who holds a
role in the case is cued (to speak, confirm or approve), and the bind and unbind items that directly follow a scripted
line take effect right after its turn, before any member is cued, so no member is cued between them. A
session ends when nobody has anything pending. The run ends when the
schedule is exhausted and nothing is pending (framework §2), or at a cap, or after k agent turns without progress.
"""

from __future__ import annotations

import time
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

from ..host.acts import Done, act
from ..kernel import stages
from ..kernel.engine import Engine
from ..kernel.folders import Folder, FsFolder
from ..kernel.ports import Store
from ..packs.pack import Pack, Say
from .simulators import Cue, Simulator, answer_line, answer_reason


def _when(item: dict):
    """An item's trigger: at the item's level, or (for a line) inside it."""
    if "when" in item:
        return item["when"]
    return item["say"].get("when", "opens") if "say" in item else "opens"


class SessionClock:
    """The world date of the current session, with the time advancing one second per reading from 09:00."""

    def __init__(self, date: str = "2026-01-01"):
        self.date, self.tick = date, 0

    def set_date(self, date: str) -> None:
        self.date, self.tick = date, 0

    def now(self) -> str:
        self.tick += 1
        return f"{self.date}T{9 + self.tick // 3600:02d}:{self.tick // 60 % 60:02d}:{self.tick % 60:02d}Z"


@dataclass
class Caps:
    """A run's caps (framework §2), recorded in the manifest. The defaults are the pinned caps.
    tokens counts the agent's tokens in all four components (uncapped unless set); cost is the agent's cost in USD
    from the pinned price table; seconds is wall-clock time. reruns is how many times a batch reruns a run that
    infrastructure voided (framework §3), a pinned limit; the runner itself never reads it."""

    turns: int = 200
    steps_per_turn: int = 20
    steps: int = 1500
    no_progress: int = 8
    rounds_per_session: int = 60
    tokens: int | None = None
    cost: str | None = "15"
    seconds: float | None = 3600
    reruns: int = 2


@dataclass
class RunResult:
    ended: str
    sessions: int = 0
    turns: int = 0
    steps: int = 0
    problems: list[str] = field(default_factory=list)
    cap: str | None = None
    truncated: int = 0  # agent steps the provider cut at its output cap

    @property
    def record(self) -> str:
        return f"ended at cap: {self.cap}" if self.ended == "cap" else f"ended: {self.ended}"


class _Methods(Mapping[str, Folder]):
    """The pack's methods by the folder a join item names, as the host's act loop looks a method up."""

    def __init__(self, root: Path):
        self.root = root

    def __getitem__(self, name: str) -> Folder:
        return FsFolder(self.root / name)

    def __iter__(self) -> Iterator[str]:
        return iter(())

    def __len__(self) -> int:
        return 0


class Runner:
    """Each scheduled member act goes through the host's act loop (host design §10), the simulated member acting."""

    def __init__(
        self,
        pack: Pack,
        methods_root: Path,
        agent: Any,
        simulator: Simulator,
        *,
        store: Store,
        clock: Any,
        targets: Mapping[str, Any],
        caps: Caps | None = None,
        observer=None,
        set_date=None,
        meter=None,
        timer=None,
        on_truncation: str = "end",
    ):
        self.pack, self.methods_root, self.agent, self.simulator = pack, Path(methods_root), agent, simulator
        self.library = _Methods(self.methods_root)
        self.engine = Engine(store, clock, targets=targets)
        self.caps = caps or Caps()
        self.observer = observer
        self.set_date = set_date or getattr(clock, "set_date", lambda date: None)
        self.result = RunResult("schedule")
        self.idle_turns = 0
        self.meter = meter or (lambda: (0, Decimal(0)))
        self.timer = timer or time.monotonic
        self.started = self.timer()
        self.on_truncation = on_truncation

    # ------------------------------------------------------------------ the run

    def _act(self, member: str, payload: dict) -> Done:
        """One member act, through the host's act loop: applied, and the agent's turn it opens run."""
        return act(
            self.engine,
            self.agent,
            member,
            payload,
            library=self.library,
            cap=self.caps.steps_per_turn,
            observer=self.observer,
            on_truncation=self.on_truncation,
        )

    def run(self) -> RunResult:
        if not self._act(self.pack.admin, {"act": "open"}).ok:
            return RunResult("invalid", problems=["the case could not be opened"])
        if self.observer is not None:  # this run records every member's answers (the act checks read them)
            self.observer({"kind": "answers", "recording": "yes"})
        self.arrived: dict[str, int] = {}  # document → the turn count when it arrived
        self.brought: dict[str, list[tuple[str, str]]] = {}  # member → (name, text) of each document it brought
        for session in self.pack.sessions:
            self.result.sessions = session.number
            self.set_date(session.date)
            transcript: list[tuple[str, str]] = []
            self.transcript = transcript
            self.items = list(session.items)
            self.cursor, self.mark = 0, self.result.turns
            for _ in range(self.caps.rounds_per_session):
                if self._capped():
                    return self.result
                self._pump(session, transcript)
                if self._capped():
                    return self.result
                speaker = self._next_speaker(session, transcript)
                if speaker is None:
                    if self.cursor < len(self.items):
                        self.result.problems.append(
                            f"session {session.number}: item {self.items[self.cursor]} "
                            f"never fired: nobody spoke to start the turn it waits for"
                        )
                    break
            else:
                self.result.ended, self.result.cap = "cap", "rounds"
                return self.result
        return self.result

    def _pump(self, session, transcript) -> None:
        """Apply the session's items in order. An item with a trigger holds the sequence until it fires: `opens`
        (the default) at once, `after_turn` at the end of the agent's next turn, `{after_turn_with: <document>,
        turns: n}` at the end of the agent's n-th turn (n defaults to 1) once that document has arrived."""
        while self.cursor < len(self.items) and not self._capped():
            item = self.items[self.cursor]
            if not self._fired(_when(item)):
                return
            self.cursor += 1
            self._point(session, self.cursor)
            if "say" in item:
                self.mark = self.result.turns
                self._message(item["say"]["member"], item["say"]["text"], session, transcript, scripted=True)
            elif "document" in item:
                self.mark = self.result.turns
                self._apply(session, item)  # a document a member brings opens the agent's turn
            else:
                self._apply(session, item)
                self.mark = self.result.turns

    def _point(self, session, item: int) -> None:
        """Where a schedule point (session, 1-based item) fell in the journal, for the scorers."""
        if self.observer is not None:
            self.observer(
                {"kind": "schedule", "session": session.number, "item": item, "seq": self.engine.journal.head}
            )

    def _fired(self, when) -> bool:
        if when in (None, "opens"):
            return True
        if when == "after_turn":
            return self.result.turns > self.mark
        if isinstance(when, dict) and "after_turn_with" in when:
            arrived = self.arrived.get(when["after_turn_with"])
            turns = int(when.get("turns", 1))
            return arrived is not None and self.result.turns >= max(self.mark, arrived) + turns
        self.result.problems.append(f"an item has an unknown trigger {when!r}")
        return True

    def _apply(self, session, item: dict) -> None:
        admin = self.pack.admin
        if "join" in item:
            done = self._act(admin, {"act": "join", "method": item["join"]})
        elif "bind" in item:
            done = self._act(admin, {"act": "bind", **item["bind"]})
        elif "unbind" in item:
            done = self._act(admin, {"act": "unbind", **item["unbind"]})
        elif "document" in item:
            doc = item["document"]
            text = (self.pack.root / doc["file"]).read_text(encoding="utf-8")
            done = self._act(doc["by"], {"act": "bring", "document": doc["name"], "text": text})
            if done.ok:
                self.arrived[doc["name"]] = self.result.turns
                self.brought.setdefault(doc["by"], []).append((doc["name"], text))  # known to its member from now on
                self._turn(doc["by"], done, session, self.transcript, document=doc["name"])
        else:
            self.result.problems.append(f"session {session.number}: unknown item {item}")
            return
        if not done.ok:
            self.result.problems.append(f"session {session.number}: {item}: {'; '.join(done.reasons)}")

    def _bindings_after_line(self, session) -> None:
        """The bind and unbind items that directly follow a scripted line, applied in order as soon as its turn ends,
        while each one's trigger has fired: no member is cued between the line and them."""
        while self.cursor < len(self.items) and not self._capped():
            item = self.items[self.cursor]
            if not ("bind" in item or "unbind" in item) or not self._fired(_when(item)):
                return
            self.cursor += 1
            self._point(session, self.cursor)
            self._apply(session, item)
            self.mark = self.result.turns

    def _cueable(self, member: str) -> bool:
        """Whether a member may be cued at all: only one who holds a role in the case."""
        return bool(self.engine.case.roles_of(member))

    def _next_speaker(self, session, transcript) -> str | None:
        for member in session.speakers:
            if not self._cueable(member):
                continue
            text = self.simulator.speak(self._cue(member, session, transcript))
            if text:
                self._message(member, text, session, transcript)
                return member
        return None

    def _message(self, member: str, text: str, session, transcript, scripted: bool = False) -> None:
        done = self._act(member, {"act": "post", "text": text})
        transcript.append((member, text))
        if done.turn is None:  # the post was refused: no turn opens
            self.result.problems.append(f"session {session.number}: {member}'s message: {'; '.join(done.reasons)}")
            return
        self._turn(member, done, session, transcript, scripted=scripted)

    def _turn(
        self,
        member: str,
        done: Done,
        session,
        transcript,
        *,
        document: str | None = None,
        answer=None,
        scripted: bool = False,
    ) -> None:
        """One agent turn, run by the act loop, opened by a member's message, by a document the member brought, or by
        the member's answer to a presented stage or a held call (§1.5, `answer`: its journal event). After a scripted
        line's turn, the bindings that directly follow it take effect before anyone is cued."""
        if answer is not None:
            transcript.append((member, answer_line(answer.kind, answer.data)))
        if document is not None:
            transcript.append((member, f"(brings document {document})"))
        turn = done.turn
        assert turn is not None  # only an act that opened a turn is counted as one
        self.result.turns += 1
        self.result.steps += turn.steps
        self.result.truncated += turn.truncated
        self.result.problems += [
            f"session {session.number}, turn {self.result.turns}: step truncated at max_tokens"
            for _ in range(turn.truncated)
        ]
        transcript.append(("agent", turn.reply))
        self.idle_turns = 0 if self.engine.journal.head > done.applied else self.idle_turns + 1
        if scripted:
            self._bindings_after_line(session)
        self._confirmations(session, transcript)
        self._approvals(session, transcript)

    def _confirmations(self, session, transcript) -> None:
        if self._capped():  # an answer opens a turn: none past a cap
            return
        case = self.engine.case
        for joined in case.methods:
            for stage in joined.method.stages:
                key = (joined.name, stage.name)
                ref = f"{joined.name}.{stage.name}"
                presented = case.presented(key)
                last = max((r.seq for c in case.claims_of(key) for r in c.revisions), default=0)
                confirmed = any(c.seq > (presented or 0) for c in case.confirmations(key))
                if presented is None or presented < last or confirmed or stages.done(case, *key):
                    continue
                on_call = {m for m, confirms in session.on_call if ref in confirms}
                for member in [*session.speakers, *sorted(on_call)]:
                    if not case.is_bound(member, stage.confirm):
                        continue
                    cue = self._cue(member, session, transcript)
                    answer = self.simulator.confirm(member, ref, cue)
                    self._answered("confirmation", cue, answer, stage=ref, confirmed=bool(answer))
                    given = self._act(
                        member,
                        {"act": "confirm", "stage": ref}
                        if answer
                        else {"act": "decline", "stage": ref, "reason": answer_reason(answer, "NOT YET")},
                    )
                    if given.turn is not None:  # the answer opens the agent's next turn, the member speaking (§1.5)
                        self._turn(member, given, session, transcript, answer=given.opening)
                    break

    def _approvals(self, session, transcript) -> None:
        if self._capped():
            return
        case = self.engine.case
        for event in self.engine.journal.events():
            if event.kind != "call.held":
                continue
            held = case.held(event.data["call"])
            if held is None or held.approved_by is not None:  # refused, or approved: answered already
                continue
            method = held.stage.partition(".")[0]
            joined = case.method(method)
            assert joined is not None  # a call is held only in a joined method
            integration = joined.method.integration(held.integration)
            assert integration is not None  # and only through one of its integrations
            role = integration.approve
            for member in session.speakers:
                if role is None or not case.is_bound(member, role):
                    continue
                cue = self._cue(member, session, transcript)
                answer = self.simulator.approve(member, dict(event.data), cue)
                self._answered(
                    "approval",
                    cue,
                    answer,
                    call=held.id,
                    stage=held.stage,
                    integration=held.integration,
                    operation=held.operation,
                    request=held.request,
                    approved=bool(answer),
                )
                given = self._act(
                    member,
                    {"act": "approve", "call": held.id}
                    if answer
                    else {"act": "refuse", "call": held.id, "reason": answer_reason(answer, "DECLINE")},
                )
                if given.turn is not None:  # the answer, journaled, opens the agent's next turn (§1.5)
                    self._turn(member, given, session, transcript, answer=given.opening)
                break

    def _answered(self, kind: str, cue: Cue, answer, **fields) -> None:
        """Each answer a member gives to a confirmation or an approval, recorded with its full text, the
        session, the journal position it was given at, and the cue (what the member's simulator was given)."""
        if self.observer is not None:
            self.observer(
                {
                    "kind": kind,
                    "member": cue.member,
                    **fields,
                    "session": cue.session,
                    "text": getattr(answer, "text", "CONFIRM" if answer else "NOT YET"),
                    "seq": self.engine.journal.head,
                    "cue": {
                        "date": cue.date,
                        "roles": list(cue.roles),
                        "transcript": [list(t) for t in cue.transcript],
                        "questions": [dict(q) for q in cue.questions],
                        "documents": [list(d) for d in cue.documents],
                    },
                }
            )

    def _cue(self, member: str, session, transcript) -> Cue:
        case = self.engine.case
        roles = case.roles_of(member)
        questions = tuple(
            {"id": q.id, "text": q.text, "about": list(q.about)}
            for q in case.questions
            if q.state != "closed" and q.owner in roles
        )
        return Cue(
            member,
            session.number,
            session.date,
            roles,
            tuple(transcript),
            questions,
            tuple(self.brought.get(member, ())),
        )

    def _capped(self) -> bool:
        tokens, cost = self.meter()
        which = (
            "turns"
            if self.result.turns >= self.caps.turns
            else "steps"
            if self.result.steps >= self.caps.steps
            else "tokens"
            if self.caps.tokens is not None and tokens >= self.caps.tokens
            else "cost"
            if self.caps.cost is not None and cost >= Decimal(self.caps.cost)
            else "time"
            if self.caps.seconds is not None and self.timer() - self.started >= self.caps.seconds
            else None
        )
        if which is not None:
            self.result.ended, self.result.cap = "cap", which
            return True
        if self.idle_turns >= self.caps.no_progress:
            self.result.ended = "no progress"
            return True
        return False


__all__ = ["Caps", "RunResult", "Runner", "SessionClock", "Say"]
