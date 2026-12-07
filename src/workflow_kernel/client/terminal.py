"""The terminal client's loop (docs/architecture/host.md, 7): one line at a time, each one member act on the case, and
after each the agent's reply, the case's new events and what awaits an answer.

A plain line is a message, sent as typed. An action starts with a slash, and mirrors the host's act one for one:
  /open [method ...]         /join <method>             /bind <member> <role>       /unbind <member> <role>
  /bring <name> <file>       /confirm <stage>           /decline <stage> [reason]   /approve <call>
  /refuse <call> [reason]    /read                      /events                     /say <text>
and four read what this run has seen, or end it:
  /status                    /show changes | <id>       /help                       /quit
A message that starts with a slash is sent with /say. A line that is only quit, exit, help or status is not sent:
the client asks whether its slash command was meant.

A stage is confirmed and a call approved only by its command, never by anything said: "yes" answers nothing.
An approval shows the exact request it lets through as it goes out, and is sent only for a call the events show
held and unanswered.

Everything shown goes through the view (view.py): what the host relays (replies, messages, names, reasons) is
untrusted, reaches the screen as inert rich Text, never as markup, and no control sequence in it reaches the
terminal. Nothing is written to disk: the case lives on the host, the events in this process's memory.

An act the host streams is shown live (view.streamed) and ends in its done, which is then handled as a JSON answer is.
A stream that ends without its done was cut: the terminal says so and shows the case's events instead. It never sends
the act again, since that would run the turn again.

Free text (a message, a decline's or a refusal's reason) is sent exactly as typed, apostrophes and quotes included: a
plain line without its surrounding spaces, /say's text past the space that follows the verb. A document is read from
the file the member names, as UTF-8 text of at most MAX_DOCUMENT bytes.

By default a turn's events are condensed (view.condensed); with verbose, each is its own line, and `/show changes`
shows the last turn's that way. The message this terminal has just posted is on screen as typed, so it is counted,
not shown again.
"""

from __future__ import annotations

import re
import shlex
import time
from collections.abc import Callable, Iterable
from pathlib import Path

from .events import EventCursor, EventGap
from .render import Awaiting
from .signin import SignInError
from .transport import Reply, Transport, TransportError, new_session_id
from .view import View

MAX_DOCUMENT = 1_000_000
HELP = __doc__.split("\n\n")[1] if __doc__ else ""
#: The client's own words that a plain line may be by habit: not sent, since the slash command was likely meant.
GUARDED = ("quit", "exit", "help", "status")


class Usage(Exception):
    """A command the terminal cannot turn into an act."""


#: The verb, and what follows it: the rest is kept exactly as typed, past the one run of spaces after the verb.
_VERB = re.compile(r"^\s*(\S+)(?:\s+(.*))?$", re.S)
#: For decline and refuse: the one stage or call id, then the reason exactly as typed.
_ID_AND_REST = re.compile(r"^(\S+)(?:\s+(.*))?$", re.S)


def payload(command: str) -> dict | None:
    """The act a line asks for; None for an empty line; Usage for a malformed one.

    A plain line is a message: its text, without its surrounding spaces. A line that starts with a slash is an action.
    Free text has no quoting rules: /say's text and the reason of /decline and /refuse are sent exactly as typed, past
    the run of spaces that follows the verb (and the id). Only /bring's arguments, a name and a file path that may hold
    spaces, are split as a shell would."""
    if not command.strip():
        return None
    if not command.lstrip().startswith("/"):
        return {"act": "post", "text": command.strip()}
    found = _VERB.match(command.lstrip()[1:])
    if found is None:
        raise Usage("usage: /<command>")
    verb, rest = found[1].lower(), found[2] or ""
    words = rest.split()

    def need(n: int, form: str) -> None:
        if len(words) != n:
            raise Usage(f"usage: /{form}")

    if verb == "open":
        return {"act": "open", "methods": words}
    if verb == "join":
        need(1, "join <method>")
        return {"act": "join", "method": words[0]}
    if verb in ("bind", "unbind"):
        need(2, f"{verb} <member> <role>")
        return {"act": verb, "member": words[0], "role": words[1]}
    if verb == "say":
        if not rest.strip():
            raise Usage("usage: /say <text>")
        return {"act": "post", "text": rest}
    if verb == "bring":
        return {"act": "bring", **_document(rest)}
    if verb in ("confirm", "approve"):
        need(1, f"{verb} <{'stage' if verb == 'confirm' else 'call'}>")
        return {"act": verb, ("stage" if verb == "confirm" else "call"): words[0]}
    if verb in ("decline", "refuse"):
        subject = "stage" if verb == "decline" else "call"
        parts = _ID_AND_REST.match(rest)
        if parts is None:
            raise Usage(f"usage: /{verb} <{subject}> [reason]")
        out = {"act": verb, subject: parts[1]}
        if parts[2] and parts[2].strip():
            out["reason"] = parts[2]
        return out
    if verb in ("read", "events"):
        return {"act": verb}
    raise Usage(f"no command /{verb} (a message that starts with a slash is sent with /say)")


def _document(rest: str) -> dict:
    """bring's name and file, split as a shell would (a path may hold spaces), and the file's text, which must be
    UTF-8 and at most MAX_DOCUMENT bytes."""
    try:
        args = shlex.split(rest)
    except ValueError as error:
        raise Usage(f"unreadable: {error}") from None
    if len(args) != 2:
        raise Usage("usage: /bring <name> <file>")
    path = Path(args[1]).expanduser()
    if not path.is_file():
        raise Usage(f"no file {args[1]}")
    if path.stat().st_size > MAX_DOCUMENT:
        raise Usage(f"a document is at most {MAX_DOCUMENT} bytes")
    try:
        text = path.read_bytes().decode("utf-8")
    except UnicodeDecodeError:
        raise Usage(f"{args[1]} is not UTF-8 text") from None
    except OSError as error:
        raise Usage(f"{args[1]} cannot be read: {error.strerror or type(error).__name__}") from None
    return {"document": args[0], "text": text}


class Terminal:
    """One member's terminal on one case: acts through the transport, events through the cursor, all of it shown
    through the view."""

    def __init__(
        self,
        transport: Transport,
        case_id: str,
        token: Callable[[], str],
        *,
        generation: Callable[[], int] = lambda: 0,
        view: View | None = None,
        cursor: EventCursor | None = None,
        monotonic: Callable[[], float] = time.monotonic,
    ):
        self.transport, self.case_id, self.token, self.generation = transport, case_id, token, generation
        self._sessions: dict[tuple[str, int], str] = {}  # (case, sign-in) -> its own runtime session id, in memory
        self.view = view or View()
        self.cursor = cursor or EventCursor()
        self.monotonic = monotonic
        self.awaiting = Awaiting()
        self.seen: list[dict] = []  # every event of this run, in journal order: status and show read them
        self.last: list[dict] = []  # the events the last poll brought: /show changes shows them
        self.own: set[int] = set()  # the seqs of the messages this terminal's last act posted
        self.stages: dict | None = None  # each stage's state as the host last computed it (a streamed act's done)

    def session_id(self) -> str:
        """This sign-in's session id for this case: minted fresh the first time, never derived from either."""
        key = (self.case_id, self.generation())
        if key not in self._sessions:
            self._sessions[key] = new_session_id()
        return self._sessions[key]

    def send(self, act: dict) -> Reply:
        token = self.token()  # first: a sign-in it may make starts a new generation, and so a new session
        return self.transport.invoke(self.session_id(), {**act, "case": self.case_id}, token)

    def act(self, act: dict) -> dict:
        reply = self.send(act)
        if reply.events is not None:  # a stream where JSON was asked for: its end is the answer
            end = next((e for e in reply.events if e.get("type") in ("done", "error")), None)
            return {"status": reply.status, **_answer(end)}
        return {"status": reply.status, **reply.body}

    def turn(self, act: dict) -> dict | None:
        """An act that may open the agent's turn: shown live if the host streams it. Its answer; None if the stream
        was cut (the case's events are then shown in its place)."""
        reply = self.send(act)
        if reply.events is None:
            return {"status": reply.status, **reply.body}
        end = self.view.streamed(reply.events, clock=self.monotonic)
        if end is None:
            self.view.problem(
                "the stream was cut before the act's end", "the act may have stopped where it was; its events follow"
            )
            return None
        return {"status": reply.status, **_answer(end)}

    def poll(self) -> bool:
        """Show every event after the cursor, then what awaits an answer. False if the events have a gap."""
        answer = self.act(self.cursor.request())
        if not answer.get("ok"):
            self._refused(answer)
            return True
        try:
            fresh = self.cursor.take(answer.get("events", []))
        except EventGap as gap:
            self.view.problem(f"fault: {gap}", "the events are not shown past it; start the client again on this case")
            return False
        for event in fresh:
            self.awaiting.take(event)
        self.seen += fresh
        self.last = fresh
        if self.view.verbose:
            self.view.changes(fresh)
            self.view.awaiting(self.awaiting)
        else:
            self.view.condensed(fresh, self.seen, self.own)
            self.view.reminders(self.awaiting, fresh)
        self.own = set()
        return True

    def _refused(self, answer: dict) -> None:
        message = [answer["message"]] if isinstance(answer.get("message"), str) else []  # the platform's own refusal
        self.view.refusal(answer.get("reasons") or message or [f"status {answer.get('status')}"])

    def _local(self, verb: str, words: list[str]) -> bool:
        """The commands that read what this run has seen, sending nothing: /status and /show."""
        if verb == "status":
            self.view.status(self.seen, self.awaiting, self.stages)
            return True
        if len(words) != 1:
            self.view.problem(
                "usage: /show changes | /show <id>", "a result's id is in its call's line, as r<n>; a held call's, h<n>"
            )
            return True
        if words[0] == "changes":
            if self.last:
                self.view.changes(self.last)
            else:
                self.view.problem("the last turn brought no events", "type /status for the case as this run has it")
            return True

        def data(kind: str, key: str) -> list[dict]:
            return [
                e["data"] for e in self.seen if e.get("kind") == kind and (e.get("data") or {}).get(key) == words[0]
            ]

        results, held = data("call.recorded", "result"), data("call.held", "call")
        if results:
            self.view.result(results[-1])
        elif held:
            self.view.held(held[-1])
        else:
            self.view.problem(
                f"no result or call {words[0]} among this case's events", "type /events to fetch new ones"
            )
        return True

    def handle(self, command: str) -> bool:
        """Carry out one line; False once the member quits (or the events break)."""
        stripped = command.strip()
        if stripped.lower() in GUARDED:
            self.view.problem(f"did you mean /{stripped.lower()}?", f"to send it as a message, type /say {stripped}")
            return True
        verb, *words = stripped.split() or [""]
        verb = verb.lower()
        if verb in ("/quit", "/exit") and not words:
            return False
        if verb == "/help" and not words:
            self.view.plain(HELP)
            return True
        if verb in ("/status", "/show"):
            return self._local(verb[1:], words)
        try:
            act = payload(stripped)
        except Usage as usage:
            self.view.problem(str(usage), "type /help for the commands")
            return True
        if act is None:
            return True
        if act["act"] == "approve":
            held = self.awaiting.calls.get(act["call"])
            if held is None:
                self.view.problem(f"no call {act['call']} awaits an approval", "type /status for the calls held")
                return True
            self.view.approving(act["call"], held)
        try:
            if act["act"] == "events":
                return self.poll()
            started = self.monotonic()
            if act["act"] == "read":
                answer = self.act(act)
                if answer.get("ok"):
                    self.view.relayed(answer.get("view", ""))
                else:
                    self._refused(answer)
                return True
            turned = self.turn(act)
            if turned is None:  # cut: the case's events show what the act committed
                going = self.poll()
                self.view.usage(self.monotonic() - started)
                return going
            answer = turned
            self.own = {
                int(e["seq"])
                for e in answer.get("events") or []
                if isinstance(e, dict)
                and e.get("kind") == "message.posted"
                and (e.get("data") or {}).get("agent") != "yes"
                and isinstance(e.get("seq"), int)
            }
            if isinstance(answer.get("stages"), dict):
                self.stages = answer["stages"]
            if not answer.get("ok"):
                self._refused(answer)
            elif answer.get("cut"):
                self.view.stopped(answer.get("reasons") or [])
            if answer.get("reply"):
                self.view.reply(answer["reply"])
            going = self.poll()
            if "reply" in answer or answer.get("cut"):
                self.view.usage(self.monotonic() - started, answer.get("usage"))
            return going
        except TransportError as error:
            self.view.problem(
                f"unreachable: {error}", "check the host is up and reachable, then send the command again"
            )
            return True
        except SignInError as error:
            self.view.problem(
                f"not signed in: {error}", "check the user name and password; the next command signs in again"
            )
            return True

    def run(self, lines: Iterable[str], *, resume: bool = False) -> int:
        """The loop over command lines (the member's input; the tests pass a list). A resumed case's events are shown
        first. 0 when the member quits, 1 on a fault in the events."""
        self.view.plain("type /help for the commands")
        if resume and not self.handle("/events"):
            return 1
        for command in lines:
            if not self.handle(command):
                return 0 if command.strip().lower() in ("/quit", "/exit") else 1
        return 0


def _answer(end: dict | None) -> dict:
    """A stream's end as an answer: a done is the act's answer; an error, or no end, a refusal naming it."""
    if end is None:
        return {"ok": False, "reasons": ["the stream ended without the act's end"]}
    if end.get("type") == "error":
        return {"ok": False, "reasons": [end.get("reason") or "the host failed during the act"]}
    return {k: v for k, v in end.items() if k != "type"}
