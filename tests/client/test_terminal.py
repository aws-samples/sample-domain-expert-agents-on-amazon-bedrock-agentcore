"""The terminal client (client/terminal.py, view.py, render.py, __main__.py; docs/architecture/host.md 7): one command a line,
each one act; after each, the reply, the new events and what awaits an answer; nothing of a token shown or written."""

import io
import sys
import threading
import time
import uuid
from pathlib import Path

import pytest
from rich.console import Console

from workflow_kernel.client import __main__ as cli
from workflow_kernel.client.render import Awaiting
from workflow_kernel.client.terminal import MAX_DOCUMENT, Terminal, Usage, payload
from workflow_kernel.client.transport import SESSION_ID, Reply, TransportError
from workflow_kernel.client.view import View, change

CASE = f"case-{uuid.uuid4()}"
TOKEN = "access-token-SECRET-0000"


def t_ok(session):
    return bool(SESSION_ID.match(session))


def ev(seq, kind, **data):
    return {"seq": seq, "kind": kind, "at": "2026-01-01T00:00:00Z", "data": data}


class Host:
    """A stand-in host: the acts it was sent, and its answers in turn; `events` answers from its journal."""

    def __init__(self, journal=(), answers=()):
        self.journal, self.answers, self.sent = list(journal), list(answers), []

    def invoke(self, case_id, act, token):
        self.sent.append((case_id, act, token))
        if act["act"] == "events":
            return Reply(200, {"ok": True, "events": [e for e in self.journal if e["seq"] > act["since"]]})
        return self.answers.pop(0) if self.answers else Reply(200, {"ok": True, "events": []})


class Screen(View):
    """The view on a console that records what it prints: plain text, wide enough that nothing wraps."""

    def __init__(self, width=200, **console):
        self.file = io.StringIO()
        options = {"color_system": None, "highlight": False, "emoji": False, **console}
        super().__init__(Console(file=self.file, width=width, **options))

    def text(self) -> str:
        return self.file.getvalue()

    def lines(self) -> list[str]:
        return [line.rstrip() for line in self.text().splitlines() if line.strip()]


def terminal(host, screen, **kwargs):
    return Terminal(host, CASE, lambda: TOKEN, view=screen, **kwargs)


POOL = ["--region", "eu-central-1", "--client-id", "c1", "--user", "ada"]


def script(monkeypatch, *commands):
    """The member's input, scripted: these lines, then the end of input. Never endless, so a missing step fails fast."""
    given = iter(commands)

    def read(prompt=""):
        try:
            return next(given)
        except StopIteration:
            raise EOFError from None

    monkeypatch.setattr("builtins.input", read)


class SignedIn:
    """Stands in for the pool's Session: always signed in, with a token; the sign-out is recorded."""

    outs: list = []

    def __init__(self, cognito, client_id, user):
        self.generation = 1

    def access_token(self):
        return TOKEN

    def sign_out(self):
        SignedIn.outs.append("out")
        return None


def test_each_command_is_one_act():
    assert payload("/open m n") == {"act": "open", "methods": ["m", "n"]}
    assert payload("/join m") == {"act": "join", "method": "m"}
    assert payload("/bind u2 r") == {"act": "bind", "member": "u2", "role": "r"}
    assert payload("/unbind u2 r") == {"act": "unbind", "member": "u2", "role": "r"}
    assert payload("d is 'p', as I said") == {"act": "post", "text": "d is 'p', as I said"}
    assert payload("/confirm m.a") == {"act": "confirm", "stage": "m.a"}
    assert payload("/decline m.a is x really i?") == {"act": "decline", "stage": "m.a", "reason": "is x really i?"}
    assert payload("/decline m.a") == {"act": "decline", "stage": "m.a"}
    assert payload("/approve h12") == {"act": "approve", "call": "h12"}
    assert payload("/refuse h12 not before Friday") == {"act": "refuse", "call": "h12", "reason": "not before Friday"}
    assert payload("/read") == {"act": "read"} and payload("/events") == {"act": "events"}
    assert payload("   ") is None


def test_a_malformed_command_is_a_usage_never_an_act(tmp_path):
    for bad in ("/join", "/bind u2", "/say", "/confirm", "/approve", "/teleport m.a", "/bring o 'unclosed", "/bring o"):
        with pytest.raises(Usage):
            payload(bad)
    with pytest.raises(Usage, match="no file"):
        payload(f"/bring o {tmp_path / 'missing.md'}")
    big = tmp_path / "big.md"
    big.write_bytes(b"x" * (MAX_DOCUMENT + 1))
    with pytest.raises(Usage, match="at most"):
        payload(f"/bring o {big}")


def test_a_document_is_read_from_the_named_file(tmp_path):
    doc = tmp_path / "o.md"
    doc.write_text("i is the one.\n")
    assert payload(f"/bring o {doc}") == {"act": "bring", "document": "o", "text": "i is the one.\n"}


def test_after_an_act_the_reply_the_new_events_and_what_awaits_an_answer():
    journal = [
        ev(1, "case.opened", admin="u1"),
        ev(2, "message.posted", message="msg2", member="u1", text="Please settle x."),
        ev(3, "message.posted", message="msg3", agent="yes", text="On it."),
        ev(4, "stage.presented", stage="m.a", by="agent"),
        ev(
            5, "call.held", call="h5", stage="m.b", integration="s", operation="change", request={"to": "h"}, by="agent"
        ),
    ]
    host = Host(journal, [Reply(200, {"ok": True, "reply": "On it.", "events": journal[1:3]})])
    screen = Screen()
    assert terminal(host, screen, monotonic=iter([10.0, 12.5]).__next__).handle("Please settle x.")
    session, act, token = host.sent[0]
    assert (act, token) == ({"act": "post", "text": "Please settle x.", "case": CASE}, TOKEN)
    assert session != CASE and CASE[5:] not in session and t_ok(session)  # the client's own session, not the case
    assert host.sent[1][1] == {"act": "events", "since": 0, "case": CASE} and host.sent[1][0] == session
    shown = screen.lines()
    # the reply, then the changes: the member's own message is on screen as typed, so it is counted, not shown again
    assert shown[:2] == ["On it.", "case · 2 events · 1 message: by u1 · 1 case opened: by u1"]
    assert "On it." not in screen.text()[len("On it.") :]  # the agent's own message is its reply, shown once
    assert shown[2] == "◆ stage m.a presented for confirmation"
    assert "no claims recorded for m.a" in shown and "/confirm m.a | /decline m.a [reason]" in shown
    assert any("held for approval: h5 · s.change" in line for line in shown) and '"to": "h"' in screen.text()
    assert "/approve h5 | /refuse h5 [reason]" in screen.text()
    assert screen.text().count('"to": "h"') == 1  # the held call's request, once
    assert shown[-1] == "2.5 s"  # the usage line closes the turn


def test_an_answered_stage_or_call_no_longer_awaits():
    awaiting = Awaiting()
    for event in (
        ev(1, "stage.presented", stage="m.a"),
        ev(2, "call.held", call="h2", integration="s", operation="change", request={}),
        ev(3, "stage.declined", stage="m.a", member="u1", reason="again"),
        ev(4, "call.refused", call="h2", member="u2"),
    ):
        awaiting.take(event)
    assert awaiting.stages == {} and awaiting.calls == {}
    declined = change(ev(3, "stage.declined", stage="m.a", member="u1", reason="again"))
    assert declined is not None and declined.plain == "[3] ◆ stage m.a declined by u1: again"


def test_a_refusal_is_shown_and_the_events_still_polled():
    host = Host([ev(1, "case.opened", admin="u1")], [Reply(200, {"ok": False, "reasons": ["not bound", "no role"]})])
    screen = Screen()
    assert terminal(host, screen).handle("hi")
    assert screen.lines() == ["refused: not bound; no role", "case · 1 event · 1 case opened: by u1"]  # every reason


def test_a_gap_in_the_events_is_a_fault_and_ends_the_run():
    host = Host([ev(1, "case.opened", admin="u1"), ev(3, "focus.changed", stage="m.a")])
    screen = Screen()
    assert terminal(host, screen).run(["/events", "never sent"]) == 1
    assert any(o.startswith("fault: the events skip from 1 to 3") for o in screen.lines())
    assert "start the client again on this case" in screen.text()  # what to do next
    assert [act["act"] for _, act, _ in host.sent] == ["events"]  # nothing after the fault


def test_an_unreachable_host_is_shown_and_the_terminal_goes_on():
    class Down:
        def invoke(self, case_id, act, token):
            raise TransportError("the host at http://127.0.0.1:1/invocations could not be reached: refused")

    screen = Screen()
    t = Terminal(Down(), CASE, lambda: TOKEN, view=screen)
    assert t.run(["say hi", "quit"]) == 0
    assert any(o.startswith("unreachable:") and "send the command again" in o for o in screen.lines())


def test_the_terminal_never_shows_a_token(capsys):
    journal = [ev(1, "case.opened", admin="u1")]
    screen = Screen()
    t = terminal(Host(journal, [Reply(200, {"ok": True, "reply": "noted", "events": []})]), screen)
    t.run(["hi", "/read", "/events", "/status", "/help", "/quit"])
    printed = capsys.readouterr()
    assert TOKEN not in screen.text() and TOKEN not in printed.out + printed.err


def serve(tmp_path):
    """The real host on loopback, its agent scripted, its identity the development one, its cases in memory."""
    import uvicorn

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "clauses"))
    from helpers import FixtureTarget, MemoryStore, TickingClock, method_files, packaged

    from workflow_kernel.adapters.scripted import say
    from workflow_kernel.host.acts import OPENERS
    from workflow_kernel.host.acts import Host as RealHost
    from workflow_kernel.host.app import make_app
    from workflow_kernel.host.identity import Identity
    from workflow_kernel.kernel.folders import MemoryFolder

    class Agent:
        def step(self, request):
            return say("noted")

    stores: dict = {}
    host = RealHost(
        lambda case: stores.setdefault(case, MemoryStore()),
        clock=TickingClock(),
        agent=Agent,
        targets=lambda: {"s": FixtureTarget(), "k": packaged()},
        library={"m": MemoryFolder(method_files())},
    )
    member = Identity("local", "u1", frozenset({OPENERS}))
    server = uvicorn.Server(
        uvicorn.Config(make_app(host, lambda a: member), host="127.0.0.1", port=0, log_level="warning")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.02)
    return server, thread


def test_the_command_line_runs_a_case_on_the_local_host(tmp_path, monkeypatch, capsys):
    server, thread = serve(tmp_path)
    try:
        port = server.servers[0].sockets[0].getsockname()[1]
        doc = tmp_path / "o.md"
        doc.write_text("i is the one.\n")
        script(monkeypatch, "/open m", "/bind u1 user", f"/bring o {doc}", "hello", "/read", "/quit")
        monkeypatch.setattr(cli, "Session", SignedIn)
        monkeypatch.setattr(cli, "cognito_client", lambda region: None)
        assert cli.main(["--local", str(port), "--case", CASE, *POOL]) == 0
        out = capsys.readouterr().out
        assert "1 case opened: by u1" in out and "1 member bound: u1 user" in out
        assert "1 document brought: o by u1" in out and "1 message: by u1" in out
        assert "noted" in [line.strip() for line in out.splitlines()]  # the reply, as Markdown
        assert "m.a" in out  # the read view: the method map and the state
    finally:
        server.should_exit = True
        thread.join(timeout=10)


def test_the_command_line_refuses_what_it_cannot_carry_out(capsys):
    for argv in (
        ["--local", "8080", "--case", "case-1", *POOL],  # not a case id, the sign-in given: refused by the case check
        ["--local", "8080", "--new", "--user", "ada"],  # signing in needs the region and the client
        ["--runtime-arn", "arn:x", "--new"],  # a deployed host needs a sign-in
        ["--new", *POOL],  # no host
    ):
        with pytest.raises(SystemExit):
            cli.main(argv)
    assert "a case id is case-<uuid>" in capsys.readouterr().err


HOSTILE = "ok\x1b[2J\x1b[31mred\x1b[0m \x1b]0;owned\x07 \x9b6n \r\x08\x7f \u202eevil\n\tnext"
#: Rich's own markup, a hyperlink among it, and a Markdown link: each must reach the screen as written, or as the address.
MARKUP = "[bold red]boom[/bold red] [link=https://evil.example]click[/link] [docs](https://evil.example/x)"


def hostile_case():
    return [
        ev(1, "message.posted", message="msg1", member="u2\x1b[1m[blink]", text=HOSTILE + " " + MARKUP),
        ev(2, "stage.declined", stage="m.a", member="u2", reason="\x1b]8;;http://x\x07link\x1b]8;;\x07 [red]no[/red]"),
        ev(3, "document.added", document="o\x1b[A[link=https://evil.example]o[/link]", by="u2", text="…"),
        ev(
            4,
            "question.raised",
            question="q4[bold]",
            owner="[reverse]analyst",
            text="[link=https://evil.example]?[/link]",
        ),
        ev(5, "call.held", call="h5", integration="s[red]", operation="change", request={"to": "[bold]h\x1b[2J"}),
        ev(
            6,
            "claim.established",
            claim="m.a.x",
            state="established",
            value="[blink]3[/blink]",
            evidence=[{"message": "msg1"}],
        ),
    ]


def test_nothing_the_host_relays_can_drive_the_terminal():
    host = Host(hostile_case(), [Reply(200, {"ok": True, "reply": HOSTILE, "events": []})])
    screen = Screen()
    terminal(host, screen).handle("say hi")
    shown = screen.text()
    for raw in ("\x1b", "\x07", "\x9b", "\r", "\x08", "\x7f", "\u202e"):
        assert raw not in shown, repr(raw)
    assert "ok\\x1b[2J\\x1b[31mred" in shown and "\\x1b]0;owned\\x07" in shown and "\\x9b6n" in shown
    assert "\\u202eevil\nnext" in shown or "\\u202eevil\n        next" in shown  # a newline passes; a tab is spaces


def test_no_relayed_string_is_read_as_rich_markup_and_no_link_hides_its_address():
    """On a real terminal, with colour: rich's own escape codes (SGR) are the only ones on screen, no hyperlink is
    made, and every bracket of relayed markup is shown as written, in a reply, a message, a name, an id or a reason."""
    host = Host(hostile_case(), [Reply(200, {"ok": True, "reply": "Done. " + MARKUP, "events": []})])
    screen = Screen(force_terminal=True, color_system="truecolor")
    screen.verbose = True  # every relayed string whole: the default view cuts names in its summary lines
    t = terminal(host, screen)
    t.handle("hi")
    t.handle("/status")
    t.handle("/approve h5")
    shown = screen.text()
    assert "\x1b]" not in shown  # no OSC: no hyperlink (OSC 8), no title
    import re

    plain = re.sub(r"\x1b\[[0-9;]*m", "", shown)
    assert "\x1b" not in plain  # past rich's own styling, nothing
    for written in (
        "[bold red]boom[/bold red]",
        "[link=https://evil.example]click[/link]",
        "u2\\x1b[1m[blink]",
        "[red]no[/red]",
        "[link=https://evil.example]o[/link]",
        "q4[bold]",
        "[reverse]analyst",
        "[link=https://evil.example]?[/link]",
        "s[red].change",
        '"[bold]h\\u001b[2J"',
        "[blink]3[/blink]",
    ):
        assert written in plain, written
    assert "docs (https://evil.example/x)" in plain  # the Markdown link shows where it goes


def test_the_user_always_signs_in_on_either_transport(monkeypatch):
    made, ran = [], []

    class FakeSession:
        def __init__(self, cognito, client_id, user):
            made.append((cognito, client_id, user))

        def access_token(self):
            return TOKEN

        def sign_out(self):
            return None

    class FakeTerminal:
        def __init__(self, transport, case_id, token, generation, view):
            ran.append((type(transport).__name__, token()))

        def run(self, lines, resume=False):
            return 0

    monkeypatch.setattr(cli, "Session", FakeSession)
    monkeypatch.setattr(cli, "Terminal", FakeTerminal)
    monkeypatch.setattr(cli, "cognito_client", lambda region: f"cognito@{region}")
    arn = f"arn:aws:bedrock-agentcore:eu-central-1:{'0' * 12}:runtime/host-Ab12"
    assert cli.main(["--local", "8080", "--new", *POOL]) == 0  # the local host takes real tokens too
    assert cli.main(["--runtime-arn", arn, "--new", *POOL]) == 0
    assert made == [("cognito@eu-central-1", "c1", "ada")] * 2
    assert ran == [("LocalTransport", TOKEN), ("AgentCoreTransport", TOKEN)]
    for missing in (["--local", "8080", "--new"], ["--runtime-arn", arn, "--new", "--region", "eu-central-1"]):
        with pytest.raises(SystemExit):
            cli.main(missing)  # no sign-in: refused, on either transport


def test_a_file_of_acts_runs_through_the_same_loop(tmp_path):
    script = tmp_path / "acts.txt"
    script.write_text("/open m\n/bind u1 user\nhello\n/quit\nnever\n")
    host = Host([ev(1, "case.opened", admin="u1")])
    assert terminal(host, Screen()).run(script.read_text().splitlines()) == 0
    assert [act["act"] for _, act, _ in host.sent if act["act"] != "events"] == ["open", "bind", "post"]


def test_free_text_is_sent_exactly_as_typed_with_no_quoting_rules():
    for text in ("I don't know", "she said \"p\", not 'q'", "two  spaces   and  three", "it's   d's  'value'  ", "'"):
        assert payload(f"/say {text}") == {"act": "post", "text": text}, text
        assert payload(text) == {"act": "post", "text": text.strip()}, text  # a plain line, without its edges
        assert payload(f"/decline m.a {text}") == {"act": "decline", "stage": "m.a", "reason": text}, text
        assert payload(f"/refuse h12 {text}") == {"act": "refuse", "call": "h12", "reason": text}, text
    assert payload("/decline plan the date isn't right")["reason"] == "the date isn't right"
    assert payload("/refuse c1 it's too early") == {"act": "refuse", "call": "c1", "reason": "it's too early"}
    assert payload("  /say   I don't know") == {"act": "post", "text": "I don't know"}  # the separator, not the text


def test_a_document_that_is_not_utf8_text_is_a_usage_and_the_loop_goes_on(tmp_path):
    binary = tmp_path / "picture.png"
    binary.write_bytes(b"\x89PNG\r\n\x1a\n\xff\xfe\x00")
    with pytest.raises(Usage, match="not UTF-8 text"):
        payload(f"/bring o {binary}")
    spaced = tmp_path / "with space.md"
    spaced.write_text("i is the one.\n")
    assert payload(f"/bring o '{spaced}'")["text"] == "i is the one.\n"  # a path with a space, quoted as in a shell
    host = Host([ev(1, "case.opened", admin="u1")])
    screen = Screen()
    assert terminal(host, screen).run([f"/bring o {binary}", "still here", "/quit"]) == 0
    assert any("not UTF-8 text" in o and "type /help for the commands" in o for o in screen.lines())
    assert [act["act"] for _, act, _ in host.sent if act["act"] != "events"] == ["post"]  # nothing sent for the file


def test_ctrl_c_stops_the_client_with_status_130(monkeypatch, capsys):
    def interrupted(prompt=""):
        raise KeyboardInterrupt

    monkeypatch.setattr("builtins.input", interrupted)
    monkeypatch.setattr(cli, "Session", SignedIn)
    monkeypatch.setattr(cli, "cognito_client", lambda region: None)
    assert cli.main(["--local", "8080", "--new", *POOL]) == cli.INTERRUPTED == 130
    assert "interrupted" in capsys.readouterr().out


def test_a_signed_in_user_is_signed_out_however_the_client_stops(monkeypatch, capsys):
    outs = []

    class FakeSession:
        def __init__(self, cognito, client_id, user):
            pass

        def access_token(self):
            return TOKEN

        def sign_out(self):
            outs.append("out")
            return "NotAuthorizedException" if len(outs) == 4 else None

    class FakeTerminal:
        def __init__(self, transport, case_id, token, generation, view):
            pass

        def run(self, lines, resume=False):
            for command in lines:
                if command == "fault":
                    return 1
                if command == "quit":
                    return 0
            return 0

    monkeypatch.setattr(cli, "Session", FakeSession)
    monkeypatch.setattr(cli, "Terminal", FakeTerminal)
    monkeypatch.setattr(cli, "cognito_client", lambda region: None)
    pool = ["--local", "8080", "--new", "--region", "eu-central-1", "--client-id", "c1", "--user", "ada"]

    def feed(*commands, interrupt=False):
        given = iter(commands)

        def read(prompt=""):
            try:
                return next(given)
            except StopIteration:
                if interrupt:
                    raise KeyboardInterrupt from None
                raise EOFError from None

        monkeypatch.setattr("builtins.input", read)

    feed("quit")
    assert cli.main(pool) == 0
    feed("say hi")  # the end of input
    assert cli.main(pool) == 0
    feed(interrupt=True)
    assert cli.main(pool) == 130
    feed("fault")
    assert cli.main(pool) == 1
    assert outs == ["out"] * 4
    printed = capsys.readouterr().out
    assert printed.count("signed out") == 4 and "did not revoke the refresh token (NotAuthorizedException)" in printed
    with pytest.raises(SystemExit):
        cli.main(["--local", "8080", "--new"])  # no sign-in, no run, so nothing to sign out
    assert len(outs) == 4


def test_a_session_id_is_minted_fresh_per_sign_in_and_per_case_and_derives_from_neither():
    generation = [1]
    host = Host([ev(1, "case.opened", admin="u1")])
    t = Terminal(host, CASE, lambda: TOKEN, generation=lambda: generation[0], view=Screen())
    first = t.session_id()
    assert first == t.session_id() and t_ok(first) and 33 <= len(first) <= 256  # the same sign-in, the same session
    assert CASE[5:] not in first and "u1" not in first and TOKEN not in first
    generation[0] += 1  # signed in again
    assert t.session_id() != first
    other = Terminal(host, f"case-{uuid.uuid4()}", lambda: TOKEN, generation=lambda: generation[0], view=Screen())
    assert other.session_id() != t.session_id()  # another case, another session
    t.handle("say hi")
    assert {session for session, _, _ in host.sent} == {t.session_id()}  # every act of the sign-in through it


def test_a_sign_in_made_by_the_act_starts_the_new_session_at_once():
    generation = [0]

    def token():
        generation[0] = 1  # the act's token comes from a sign-in made just now
        return TOKEN

    host = Host()
    t = Terminal(host, CASE, token, generation=lambda: generation[0], view=Screen())
    t.handle("say hi")
    assert host.sent[0][0] == t._sessions[(CASE, 1)] and (CASE, 0) not in t._sessions


ARN = f"arn:aws:bedrock-agentcore:eu-central-1:{'0' * 12}:runtime/host-Ab12"


def test_the_screen_opens_on_the_case_and_the_member_and_ends_with_the_command_that_resumes_it(monkeypatch):
    monkeypatch.setattr(cli, "Session", SignedIn)
    monkeypatch.setattr(cli, "cognito_client", lambda region: None)
    for where, tail in ((["--local", "8080"], "--local 8080"), (["--runtime-arn", ARN], f"--runtime-arn {ARN}")):
        screen = Screen(width=120)  # narrower than the resume line, which never wraps
        script(monkeypatch, "quit")
        assert cli.main([*where, "--case", CASE, *POOL[:-1], "ada lovelace"], view=screen) == 0
        shown = screen.lines()
        assert shown[0].startswith("─") and f"case {CASE} · signed in as ada lovelace" in shown[0]
        resume = (
            f"workflow-kernel-client {tail} --region eu-central-1 --client-id c1 --user 'ada lovelace' --case {CASE}"
        )
        assert shown[-1] == f"resume this case with: {resume}"  # one line, quoted as a shell reads it


def test_a_refused_sign_in_stops_the_client_before_any_act(monkeypatch):
    from workflow_kernel.client.signin import SignInError

    class Refused(SignedIn):
        def access_token(self):
            raise SignInError("InitiateAuth refused: NotAuthorizedException", "NotAuthorizedException")

    sent: list = []
    monkeypatch.setattr(cli, "Session", Refused)
    monkeypatch.setattr(cli, "cognito_client", lambda region: None)
    monkeypatch.setattr(cli.LocalTransport, "invoke", lambda self, *a: sent.append(a))
    script(monkeypatch, "say hi")  # were sign-in skipped, this act would be sent, then the input ends
    screen = Screen()
    assert cli.main(["--local", "8080", "--new", *POOL], view=screen) == 1
    assert sent == []
    assert screen.lines()[0] == (
        "sign-in refused: InitiateAuth refused: NotAuthorizedException — check the user name and password, then run the"
        " client again"
    )


def test_the_reply_is_rendered_as_markdown_above_the_record_changes():
    reply = "# Summary\n\nThe date is **settled**:\n\n- `d` = 2026-12-24\n- source: the order"
    host = Host([ev(1, "focus.changed", stage="m.a")], [Reply(200, {"ok": True, "reply": reply, "events": []})])
    screen = Screen(width=80)
    terminal(host, screen).handle("go")
    shown = screen.lines()
    assert "Summary" in shown[0] and "#" not in shown[0]
    assert "The date is settled:" in shown and "**" not in screen.text()
    assert any(line.lstrip().startswith("• d = 2026-12-24") for line in shown)
    assert shown.index("m.a · 1 event · in focus") > shown.index("The date is settled:")


def test_record_changes_are_compact_and_a_calls_result_is_hidden_until_asked_for():
    journal = [
        ev(
            1,
            "claim.established",
            claim="m.a.d",
            state="established",
            value="2026-12-24",
            evidence=[{"message": "msg0"}, {"quote": {"document": "o", "version": 1, "passage": "p"}}, {"quote": {}}],
        ),
        ev(2, "claim.established", claim="m.a.e", state="absent", value=None, reading="unknown", evidence=[]),
        ev(3, "question.raised", question="q3", owner="analyst", text="Which date?"),
        ev(4, "question.proposed", question="q3"),
        ev(5, "question.closed", question="q3"),
        ev(6, "focus.changed", stage="m.b"),
        ev(
            7,
            "call.recorded",
            result="r7",
            integration="s",
            operation="look",
            request={"id": 7},
            response={"secret-ish": "the full response"},
        ),
        ev(
            8,
            "delivery",
            method="m",
            revision=2,
            parts={"summary": "…"},
            stamp={"decisions": [{"claim": "m.a.d"}], "assumptions": [], "gaps": [{"claim": "m.a.e"}]},
        ),
        ev(9, "claim.retracted", claim="m.a.d"),
        ev(10, "contract.recorded", contract="c"),
        ev(11, "something.new", x=1),
    ]
    screen = Screen()
    screen.verbose = True  # today's lines, one an event
    t = terminal(Host(journal), screen)
    t.handle("/events")
    shown = screen.lines()
    assert "[1] claim m.a.d established = 2026-12-24 · cites 1 message, 2 quote" in shown
    assert "[2] claim m.a.e absent (unknown) · no citation" in shown
    assert "[3] ? q3 for analyst: Which date?" in shown
    assert "[4] ? q3 an answer proposed" in shown and "[5] ? q3 closed" in shown
    assert "[6] → focus on m.b" in shown
    assert any("s.look → r7 ok" in line for line in shown) and "/show r7 for its result" in screen.text()
    assert "the full response" not in screen.text()  # hidden until asked for
    assert "[8] ■ delivered m revision 2 · decisions 1, assumptions 0, gaps 1" in shown
    assert "[9] claim m.a.d retracted" in shown and "[11] something.new" in shown
    assert not any(line.startswith("[10]") for line in shown)
    t.handle("/show r7")
    assert "the full response" in screen.text() and "result r7 · s.look" in screen.text()
    t.handle("/show r99")
    assert screen.lines()[-1] == "no result or call r99 among this case's events — type /events to fetch new ones"
    assert [act["act"] for _, act, _ in t.transport.sent] == ["events"]  # show and status send nothing


def test_an_approval_is_its_command_alone_and_shows_the_exact_request_it_lets_through():
    request = {"to": "h", "amount": {"value": 120, "currency": "EUR"}, "note": "for 'q'"}
    journal = [ev(1, "call.held", call="h1", integration="s", operation="change", request=request, by="agent")]
    host = Host(journal)
    screen = Screen()
    t = terminal(host, screen)
    t.handle("/events")
    t.handle("approve h1, yes, go ahead")  # free text approves nothing
    assert host.sent[1][1] == {"act": "post", "text": "approve h1, yes, go ahead", "case": CASE}
    before = len(screen.text())
    t.handle("/approve h1")
    assert host.sent[-2][1] == {"act": "approve", "call": "h1", "case": CASE}
    approving = screen.text()[before:]
    assert "approving h1 · s.change" in approving
    for line in ('"amount": {', '"currency": "EUR",', '"value": 120', '"note": "for \'q\'",', '"to": "h"'):
        assert line in approving, line  # every field, as sent
    sent = len(host.sent)
    t.handle("/approve h9")
    assert len(host.sent) == sent  # a call the events show no hold of is never approved
    assert screen.lines()[-1] == "no call h9 awaits an approval — type /status for the calls held"


def test_the_status_view_shows_stages_questions_by_role_held_calls_and_the_deliverable():
    journal = [
        ev(1, "focus.changed", stage="m.a"),
        ev(2, "stage.presented", stage="m.a"),
        ev(3, "stage.confirmed", stage="m.a", member="u1"),
        ev(4, "focus.changed", stage="m.b"),
        ev(5, "question.raised", question="q5", owner="reviewer", text="Is p right?"),
        ev(6, "question.raised", question="q6", owner="analyst", text="Which d?"),
        ev(7, "question.raised", question="q7", owner="analyst", text="Closed one"),
        ev(8, "question.closed", question="q7"),
        ev(9, "question.proposed", question="q6"),
        ev(10, "call.held", call="h10", integration="s", operation="change", request={"to": "h"}),
        ev(11, "delivery", method="m", revision=1, stamp={"decisions": []}),
        ev(12, "delivery", method="m", revision=2, stamp={"decisions": [{"claim": "m.a.d"}], "gaps": []}),
    ]
    screen = Screen()
    t = terminal(Host(journal), screen)
    t.handle("/events")
    before = len(screen.text())
    t.handle("/status")
    status = [line for line in screen.text()[before:].splitlines() if line.strip()]
    flat = "\n".join(status)
    assert any("m.a" in line and "confirmed" in line for line in status)
    assert any("m.b" in line and "in work · focus" in line for line in status)
    assert "q7" not in flat
    analyst, reviewer = (next(i for i, line in enumerate(status) if role in line) for role in ("analyst", "reviewer"))
    assert analyst < reviewer  # by role
    assert any("q6" in line and "answer proposed" in line for line in status)
    assert any("h10" in line and "s.change" in line for line in status)
    assert "deliverable m · revision 2" in flat and "revision 1" not in flat
    assert "decisions 1:" in flat and "m.a.d" in flat
    empty = Screen()
    terminal(Host(), empty).handle("/status")
    assert empty.lines() == ["nothing recorded yet"]


def test_a_usage_line_follows_each_turn_and_nothing_else():
    answers = [
        Reply(200, {"ok": True, "reply": "noted", "events": []}),
        Reply(200, {"ok": True, "view": "the map"}),
        Reply(200, {"ok": True, "events": []}),  # an act that opens no turn: a bind
        Reply(200, {"ok": True, "reasons": ["the act's cap of 720 s was reached"], "cut": True, "events": []}),
    ]
    clock = iter([1.0, 4.25, 10.0, 20.0, 30.0, 31.0])
    screen = Screen()
    t = terminal(Host(answers=answers), screen, monotonic=clock.__next__)
    for command in ("hi", "/read", "/bind u2 r", "go on"):
        t.handle(command)
    shown = screen.lines()
    assert [line for line in shown if line.endswith(" s")] == ["3.2 s", "1.0 s"]
    assert shown[shown.index("3.2 s") - 1] == "noted"
    assert (
        "stopped: the act's cap of 720 s was reached — what the agent recorded stands; your next act carries on"
        in shown
    )


def test_a_sign_in_lost_mid_run_says_what_to_do_and_the_loop_goes_on():
    from workflow_kernel.client.signin import SignInError

    calls = []

    def token():
        calls.append(1)
        if len(calls) == 1:
            raise SignInError("RespondToAuthChallenge refused: CodeMismatchException", "CodeMismatchException")
        return TOKEN

    host = Host()
    screen = Screen()
    assert Terminal(host, CASE, token, view=screen).run(["say hi", "say again", "quit"]) == 0
    assert (
        "not signed in: RespondToAuthChallenge refused: CodeMismatchException — check the user name and password; the"
        " next command signs in again" in screen.lines()
    )
    assert [act["act"] for _, act, _ in host.sent] == ["post", "events"]


def test_a_resumed_case_shows_its_events_before_the_first_command():
    host = Host([ev(1, "case.opened", admin="u1"), ev(2, "stage.presented", stage="m.a")])
    screen = Screen()
    assert terminal(host, screen).run(["quit"], resume=True) == 0
    assert [act["act"] for _, act, _ in host.sent] == ["events"]
    assert "case · 1 event · 1 case opened: by u1" in screen.lines()
    assert "◆ stage m.a presented for confirmation" in screen.lines()
    assert "/confirm m.a | /decline m.a [reason]" in screen.lines()
    fresh = Host([ev(1, "case.opened", admin="u1")])
    assert terminal(fresh, Screen()).run(["quit"]) == 0 and fresh.sent == []  # a new case: nothing to show yet
