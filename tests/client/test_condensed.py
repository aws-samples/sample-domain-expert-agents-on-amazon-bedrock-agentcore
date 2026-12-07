"""The terminal client's input and its condensed view (client/terminal.py, condense.py, view.py): a plain line is a
message and an action takes a slash; a turn's events are one summary line per stage, counted, in journal order, each
item cut by length; what needs a person's action, and every refusal, is shown in full; a stage put up for confirmation
comes with its review table; verbose and `/show changes` show every event as the client always has. The client keys
only on what the engine defines for every method, and names no pack's method, stage, role or system."""

import ast
import io
import re
import sys
import uuid
from pathlib import Path

import pytest
import yaml
from rich.console import Console

from workflow_kernel.client import __main__ as cli
from workflow_kernel.client.condense import ITEM_WIDTH, LIST_MAX, condense
from workflow_kernel.client.terminal import Terminal, Usage, payload
from workflow_kernel.client.transport import Reply
from workflow_kernel.client.view import View

ROOT = Path(__file__).resolve().parents[2]
CLIENT = ROOT / "src" / "workflow_kernel" / "client"
CASE = f"case-{uuid.uuid4()}"


def ev(seq, kind, **data):
    return {"seq": seq, "kind": kind, "at": "2026-01-01T00:00:00Z", "data": data}


def subject(expectation, stage="a", **more):
    return {"method": "m", "stage": stage, "expectation": expectation, **more}


class Host:
    """A stand-in host: the acts it was sent, its answers in turn; `events` answers from its journal."""

    def __init__(self, journal=(), answers=()):
        self.journal, self.answers, self.sent = list(journal), list(answers), []

    def invoke(self, case_id, act, token):
        self.sent.append(act)
        if act["act"] == "events":
            return Reply(200, {"ok": True, "events": [e for e in self.journal if e["seq"] > act["since"]]})
        return self.answers.pop(0) if self.answers else Reply(200, {"ok": True, "events": []})


def screen(width=100, verbose=False, **options):
    file = io.StringIO()
    console = Console(file=file, width=width, **{"color_system": None, "highlight": False, "emoji": False, **options})
    return file, View(console, verbose=verbose)


def lines(file) -> list[str]:
    return [line.rstrip() for line in file.getvalue().splitlines() if line.strip()]


def terminal(host, view, **kwargs):
    return Terminal(host, CASE, lambda: "token", view=view, **kwargs)


# --------------------------------------------------------------------------- input


def test_a_plain_line_is_a_message_and_an_action_takes_a_slash():
    assert payload("Please settle x.") == {"act": "post", "text": "Please settle x."}
    assert payload("  is x really i?  ") == {"act": "post", "text": "is x really i?"}
    assert payload("/CONFIRM m.a") == {"act": "confirm", "stage": "m.a"}  # the verb in any case
    assert payload("/say /m.a is the stage") == {"act": "post", "text": "/m.a is the stage"}  # a message with a slash
    assert payload("/say  two  spaces ") == {"act": "post", "text": "two  spaces "}  # /say's text exactly as typed
    for bad in ("/", "/teleport m.a", "/confrim m.a"):
        with pytest.raises(Usage, match="/"):
            payload(bad)


def test_an_unknown_action_is_a_usage_and_is_never_sent():
    host = Host()
    file, view = screen(width=200)
    t = terminal(host, view)
    assert t.handle("/confrim m.a")
    assert host.sent == []  # a mistyped action never becomes a message
    assert lines(file) == [
        "no command /confrim (a message that starts with a slash is sent with /say) — type /help for the commands"
    ]


def test_a_line_that_is_only_one_of_the_clients_words_is_not_sent():
    host = Host()
    file, view = screen()
    t = terminal(host, view)
    for word in ("quit", "Exit", "help", "STATUS"):
        assert t.handle(word)
    assert host.sent == []  # no message, and so no agent's turn
    assert lines(file)[0] == "did you mean /quit? — to send it as a message, type /say quit"
    t.handle("/say quit")
    t.handle("quit now")
    assert [a["text"] for a in host.sent if a["act"] == "post"] == ["quit", "quit now"]
    assert t.run(["/quit"]) == 0


def test_the_verbose_flag_makes_the_view_show_every_event(monkeypatch):
    seen = []

    class Signed:
        generation = 1

        def __init__(self, *args):
            pass

        def access_token(self):
            return "token"

        def sign_out(self):
            return None

    class Quits:
        def __init__(self, transport, case_id, token, generation, view):
            seen.append(view.verbose)

        def run(self, lines, resume=False):
            return 0

    monkeypatch.setattr(cli, "Session", Signed)
    monkeypatch.setattr(cli, "Terminal", Quits)
    monkeypatch.setattr(cli, "cognito_client", lambda region: None)
    pool = ["--local", "8080", "--new", "--region", "eu-central-1", "--client-id", "c1", "--user", "ada"]
    assert cli.main(pool) == 0 and cli.main([*pool, "--verbose"]) == 0
    assert seen == [False, True]


# --------------------------------------------------------------------------- the summary lines


TURN = [
    ev(1, "message.posted", message="msg1", member="u1", text="Settle x."),
    ev(2, "focus.changed", stage="m.a", by="agent"),
    ev(3, "call.recorded", result="r3", stage="m.a", integration="s", operation="find", request={}, response={}),
    ev(4, "claim.established", claim="m.a.x", subject=subject("x"), state="established", value=["i"], evidence=[]),
    ev(5, "claim.established", claim="m.a.e", subject=subject("e"), state="absent", value=None, evidence=[]),
    ev(6, "question.raised", question="q6", stage="m.a", owner="r", about=[], text="Which p?"),
    ev(7, "question.closed", question="q6", basis={"message": "msg1"}),
    ev(8, "stage.confirmed", stage="m.a", member="u1", claims={}),
    ev(9, "focus.changed", stage="m.b", by="engine"),
    ev(10, "claim.established", claim="m.b.y", subject=subject("y", "b"), state="assumed", value="2", evidence=[]),
    ev(11, "member.bound", member="u2", role="r", by="u1"),
    ev(12, "message.posted", message="msg12", agent="yes", text="Done."),
    ev(13, "claim.retracted", claim="m.a.x", reason="not i after all"),  # its stage, from the claim's
]


def test_a_turns_events_are_one_line_per_stage_counted_and_in_journal_order():
    summary, full = condense(TURN, TURN, own={1})
    assert [line.words() for line in summary] == [
        'm.a · 7 events · in focus · 2 values recorded: x ["i"] · e (absent) · 1 claim retracted: m.a.x · 1 question'
        " closed: q6 · 1 call recorded: s.find → r3 · 1 confirmation: by u1",
        "m.b · 2 events · in focus · 1 value recorded: y 2 (assumed)",
        "case · 2 events · 1 message: by u1 · 1 member bound: u2 r",
    ]
    assert [e["seq"] for e in full] == [6]  # the question for a role, in full


def test_every_event_of_a_turn_is_counted_on_a_line_or_shown_in_full():
    summary, full = condense(TURN, TURN, own={1})
    replies = [e for e in TURN if e["kind"] == "message.posted" and e["data"].get("agent") == "yes"]
    assert sum(len(line.events) for line in summary) + len(full) + len(replies) == len(TURN)
    for line in summary:  # and each line's parts count every event it stands for
        counted = sum(int(part.split(" ", 1)[0]) for part in line.parts() if part[0].isdigit())
        focus = sum(1 for e in line.events if e["kind"] == "focus.changed")
        assert counted + focus == len(line.events), line.words()


def test_each_item_is_cut_by_length_and_a_long_part_says_how_many_more():
    long = "a value that runs on well past the width an item of a summary line keeps"
    turn = [
        ev(i, "claim.established", claim=f"m.a.c{i}", subject=subject(f"c{i}"), state="established", value=long)
        for i in range(1, LIST_MAX + 3)
    ]
    (line,), _ = condense(turn, turn)
    (part,) = line.parts()
    head, items = part.split(": ", 1)
    assert head == f"{LIST_MAX + 2} values recorded"
    listed = items.split(" · ")
    assert listed[-1] == "+2 more" and len(listed) == LIST_MAX + 1
    assert all(len(item) == ITEM_WIDTH and item.endswith("…") for item in listed[:-1])
    assert listed[0] == f"c1 {long}"[: ITEM_WIDTH - 1] + "…"  # the start, as written: cut, never re-worded


# --------------------------------------------------------------------------- shown in full


def test_what_needs_a_persons_answer_and_every_refusal_are_shown_in_full():
    long = "a reason that is far longer than any item of a summary line may be, and is shown whole"
    journal = [
        ev(1, "message.posted", message="msg1", member="u2", text=long),
        ev(2, "question.raised", question="q2", stage="m.a", owner="r", about=[], text=long),
        ev(3, "stage.declined", stage="m.a", member="u1", reason=long),
        ev(4, "call.held", call="h4", stage="m.a", integration="s", operation="change", request={"to": long}),
        ev(5, "call.refused", call="h4", member="u2", reason=long),
        ev(6, "stage.presented", stage="m.a", by="agent"),
        ev(7, "delivery", method="m", revision=1, parts={}, stamp={"decisions": [{"claim": "m.a.d"}], "gaps": []}),
    ]
    file, view = screen(width=200)
    t = terminal(Host(journal, [Reply(200, {"ok": False, "reasons": ["G3: " + long]})]), view)
    t.handle("go")
    shown = lines(file)
    assert shown[0] == f"refused: G3: {long}"
    assert f"u2: {long}" in shown and f"? q2 for r: {long}" in shown
    assert f"◆ stage m.a declined by u1: {long}" in shown and f"call h4 refused by u2: {long}" in shown
    assert any("held for approval: h4 · s.change" in line for line in shown) and long in file.getvalue()
    assert "/approve h4" not in file.getvalue()  # refused later in the same batch: it asks for no answer
    assert "◆ stage m.a presented for confirmation" in shown and "/confirm m.a | /decline m.a [reason]" in shown
    assert "■ delivered m revision 1 · decisions 1, gaps 0" in shown
    assert any("deliverable m · revision 1" in line for line in shown) and '"m.a.d"' in file.getvalue()
    assert not any(line.startswith(("m.a ·", "case ·")) for line in shown)  # none of them condensed


def test_a_message_shows_its_speaker_and_this_terminals_own_is_counted_not_shown_again():
    journal = [
        ev(1, "message.posted", message="msg1", member="u1", text="Settle x."),
        ev(2, "message.posted", message="msg2", member="u2", text="x is i."),
        ev(3, "message.posted", message="msg3", agent="yes", text="Noted."),
    ]
    file, view = screen()
    answer = Reply(200, {"ok": True, "reply": "Noted.", "events": journal[:1] + journal[2:]})
    terminal(Host(journal, [answer]), view).handle("Settle x.")
    shown = lines(file)
    assert shown[:3] == ["Noted.", "case · 1 event · 1 message: by u1", "u2: x is i."]
    assert "Settle x." not in file.getvalue()  # on screen as typed; not printed again


def test_a_held_calls_request_is_shown_once_then_reminded_in_one_line():
    held = ev(1, "call.held", call="h1", stage="m.a", integration="s", operation="change", request={"to": "h"})
    host = Host([held])
    file, view = screen()
    t = terminal(host, view)
    t.handle("go")
    assert not any(line.startswith("awaiting call") for line in lines(file))  # its panel is this turn's reminder
    t.handle("and again")
    text = file.getvalue()
    assert text.count('"to": "h"') == 1  # the panel, once
    assert lines(file)[-1] == "awaiting call h1 · s.change: /approve h1 | /refuse h1 [reason]"
    t.handle("/show h1")
    t.handle("/status")
    assert file.getvalue().count('"to": "h"') == 3  # /show and /status show the request again


def test_a_stage_or_call_answered_later_in_the_same_batch_asks_for_no_answer():
    """A catch-up (or a turn) that holds a stage's presentation and its confirmation, or a call's hold and its
    approval, shows each without the review table or the hints: it no longer awaits anyone. A stage still awaiting
    confirmation at the end of the batch keeps both."""
    batch = [
        ev(1, "focus.changed", stage="m.a", by="agent"),
        ev(2, "claim.established", claim="m.a.x", subject=subject("x"), state="established", value="i", evidence=[]),
        ev(3, "stage.presented", stage="m.a", by="agent"),
        ev(4, "stage.confirmed", stage="m.a", member="u1", claims={}),
        ev(5, "focus.changed", stage="m.b", by="engine"),
        ev(6, "call.held", call="h6", stage="m.b", integration="s", operation="change", request={"to": "h"}),
        ev(7, "call.approved", call="h6", member="u2"),
        ev(8, "call.recorded", result="r8", stage="m.b", integration="s", operation="change", request={}, response={}),
        ev(
            9,
            "claim.established",
            claim="m.b.y",
            subject=subject("y", "b"),
            state="established",
            value="j",
            evidence=[],
        ),
        ev(10, "stage.presented", stage="m.b", by="agent"),
    ]
    file, view = screen(width=200)
    terminal(Host(batch), view).run([], resume=True)
    shown = lines(file)
    text = file.getvalue()
    assert "◆ stage m.a presented for confirmation" in shown and "◆ stage m.b presented for confirmation" in shown
    assert "review: m.a" not in text and "/confirm m.a" not in text  # confirmed later in the batch
    assert any("held for approval: h6 · s.change" in line for line in shown) and '"to": "h"' in text
    assert "/approve h6" not in text and "awaiting call h6" not in text  # approved later in the batch
    assert "review: m.b" in text and "/confirm m.b | /decline m.b [reason]" in shown  # still awaiting
    assert any("1 confirmation: by u1" in line for line in shown) and any(
        "1 call approved: h6 by u2" in line for line in shown
    )
    summary, full = condense(batch, batch)
    assert sum(len(line.events) for line in summary) + len(full) == len(batch)  # B4: every event counted or shown


# --------------------------------------------------------------------------- the review table


def test_the_review_table_holds_each_claims_latest_value_whole_and_what_it_cites():
    long = "a value whose every word stays, wrapped inside its column and never cut short by the client"
    journal = [
        ev(1, "message.posted", message="msg1", member="u1", text="d is p."),
        ev(2, "claim.established", claim="m.a.x", subject=subject("x"), state="established", value="old", evidence=[]),
        ev(
            3,
            "claim.established",
            claim="m.a.x",
            subject=subject("x"),
            state="established",
            value=long,
            evidence=[
                {"quote": {"document": "o", "version": 2, "passage": "x is here"}},
                {"pointer": {"result": "r9", "path": ["found", "[0]"]}},
            ],
        ),
        ev(
            4,
            "claim.established",
            claim="m.a.d",
            subject=subject("d"),
            state="established",
            value="p",
            evidence=[{"message": "msg1"}, {"claim": {"id": "m.a.x", "revision": 2}}],
            decided_by="u1",
        ),
        ev(5, "claim.established", claim="m.a.g", subject=subject("g"), state="established", value="z", evidence=[]),
        ev(6, "claim.retracted", claim="m.a.g", reason="wrong"),
        ev(
            7,
            "claim.established",
            claim="m.a.s[k1].n",
            subject=subject("s", record="k1", attribute="n"),
            state="absent",
            value=None,
            reading="unknown",
            evidence=[],
        ),
        ev(
            8,
            "claim.established",
            claim="m.b.y",
            subject=subject("y", "b"),
            state="established",
            value="w",
            evidence=[],
        ),
        ev(9, "stage.presented", stage="m.a", by="agent"),
    ]
    file, view = screen(width=80)
    terminal(Host(journal), view).handle("go")
    table = file.getvalue().split("review: m.a", 1)[1]
    cells = " ".join(re.findall(r"│([^│\n]*)", table))
    words = " ".join(cells.split())
    assert all(word in words for word in long.split()) and "…" not in table  # whole, wrapped
    claims = [cell.split()[0] for cell in re.findall(r"^│ (\S[^│]*)│", table, re.M)]
    assert claims == ["x", "d", "s[k1].n"]  # each claim once, at its latest; none retracted; no other stage's
    assert "old" not in words
    for cited in ("quote o v2 'x is here'", "pointer r9 found.[0]", "message msg1 (u1)", "claim m.a.x rev 2"):
        assert cited in words, cited
    assert "decided by u1" in words and "s[k1].n" in words and "absent (unknown)" in words


# --------------------------------------------------------------------------- verbose, and /show changes


#: One turn as the client showed it before the condensed view (rendered at 100 columns), and the only change verbose
#: makes to it: each command it names takes its slash.
TODAY = """\
Done: a is up for confirmation.
[1] case opened by u1
[2] method m joined
[4] u1 bound to user
[5] u2 bound to r
[6] u1 brought document o
[7] u1: Please settle x.
[8] → focus on m.a
╭─ s.find → r9 ok ─────────────╮
│ {                            │
│   "q": "x",                  │
│   "within": "the whole of o" │
│ }                            │
│ show r9 for its result       │
╰──────────────────────────────╯
[10] claim m.a.x established = ["i"] · cites 1 pointer
[11] claim m.a.d established = p · cites 1 message, 1 quote
[12] claim m.a.e absent (unknown) · no citation
[13] ? q13 for r: Is e known anywhere?
[14] ◆ stage m.a presented for confirmation
╭─ held for approval: h15 · s.change ─╮
│ {                                   │
│   "to": "h"                         │
│ }                                   │
╰─────────────────────────────────────╯
awaiting stage m.a: confirm m.a | decline m.a [reason]
╭─ awaiting call h15 · s.change ───────────────────────────────────────────────────────────────────╮
│ {                                                                                                │
│   "to": "h"                                                                                      │
│ }                                                                                                │
│ approve h15 | refuse h15 [reason]                                                                │
╰──────────────────────────────────────────────────────────────────────────────────────────────────╯
2.5 s
"""
SLASHED = re.compile(r"/(show|confirm|decline|approve|refuse) ")


def scripted_turn():
    def x(name):
        return subject(name)

    journal = [
        ev(1, "case.opened", admin="u1"),
        ev(2, "method.joined", method="m", hash="h", files={}, by="u1"),
        ev(3, "contract.recorded", system="s", target="t", version="1"),
        ev(4, "member.bound", member="u1", role="user", by="u1"),
        ev(5, "member.bound", member="u2", role="r", by="u1"),
        ev(6, "document.added", document="o", text="i is the one.", by="u1"),
        ev(7, "message.posted", message="msg7", member="u1", text="Please settle x."),
        ev(8, "focus.changed", stage="m.a", by="agent"),
        ev(
            9,
            "call.recorded",
            result="r9",
            stage="m.a",
            integration="s",
            operation="find",
            request={"q": "x", "within": "the whole of o"},
            response={"found": ["i"]},
            target="t",
            target_version="1",
        ),
        ev(
            10,
            "claim.established",
            claim="m.a.x",
            subject=x("x"),
            state="established",
            value=["i"],
            evidence=[{"pointer": {"result": "r9", "path": ["found", "[0]"]}}],
            by="agent",
        ),
        ev(
            11,
            "claim.established",
            claim="m.a.d",
            subject=x("d"),
            state="established",
            value="p",
            evidence=[{"message": "msg7"}, {"quote": {"document": "o", "version": 1, "passage": "i is the one."}}],
            by="agent",
            decided_by="u1",
        ),
        ev(
            12,
            "claim.established",
            claim="m.a.e",
            subject=x("e"),
            state="absent",
            value=None,
            reading="unknown",
            evidence=[],
            by="agent",
        ),
        ev(
            13,
            "question.raised",
            question="q13",
            stage="m.a",
            owner="r",
            about=[{"expectation": "m.a.e"}],
            text="Is e known anywhere?",
            by="agent",
        ),
        ev(14, "stage.presented", stage="m.a", by="agent"),
        ev(
            15,
            "call.held",
            call="h15",
            stage="m.a",
            integration="s",
            operation="change",
            request={"to": "h"},
            by="agent",
        ),
        ev(16, "message.posted", message="msg16", agent="yes", text="Done: a is up for confirmation."),
    ]
    reply = Reply(200, {"ok": True, "reply": "Done: a is up for confirmation.", "events": journal[6:]})
    return Host(journal, [reply])


def unslashed(text: str) -> str:
    """The text as the client wrote it before the commands took a slash: each hint without it, each panel's padding
    as before (one space for each slash taken out, put back before the panel's right edge)."""
    out = []
    for line in text.splitlines():
        taken = len(SLASHED.findall(line))
        line = SLASHED.sub(r"\1 ", line).rstrip()
        if taken and line.endswith("│"):
            line = line[:-1] + " " * taken + "│"
        out.append(line)
    return "\n".join(out) + "\n"


def test_verbose_shows_a_turn_as_the_client_did_before_with_each_command_slashed():
    file, view = screen(verbose=True)
    terminal(scripted_turn(), view, monotonic=iter([10.0, 12.5]).__next__).handle("Please settle x.")
    assert unslashed(file.getvalue()) == TODAY


def test_show_changes_shows_the_last_turn_as_verbose_does():
    file, view = screen()
    t = terminal(scripted_turn(), view, monotonic=iter([10.0, 12.5]).__next__)
    t.handle("Please settle x.")
    before = len(file.getvalue())
    t.handle("/show changes")
    shown = file.getvalue()[before:]
    verbose_file, verbose = screen(verbose=True)
    verbose.changes(t.last)
    assert shown == verbose_file.getvalue() and "[11] claim m.a.d established = p" in shown


# --------------------------------------------------------------------------- inert, by default too


def test_the_default_view_lets_no_relayed_string_drive_the_terminal():
    hostile = "ok\x1b[2J\x1b]8;;http://x\x07link\x1b]8;;\x07 [bold red]boom[/bold red]"
    journal = [
        ev(1, "message.posted", message="msg1", member="u2[blink]", text=hostile),
        ev(
            2,
            "claim.established",
            claim="m.a.x",
            subject=subject("x\x1b[31m"),
            state="established",
            value=hostile,
            evidence=[{"message": "msg1"}],
        ),
        ev(3, "question.raised", question="q3", stage="m.a", owner="[reverse]r", about=[], text=hostile),
        ev(4, "stage.presented", stage="m.a", by="agent"),
    ]
    file, view = screen(width=200, force_terminal=True, color_system="truecolor")
    terminal(Host(journal), view).handle("go")
    shown = file.getvalue()
    assert "\x1b]" not in shown and "\x07" not in shown  # no OSC: no hyperlink, no title
    plain = re.sub(r"\x1b\[[0-9;]*m", "", shown)
    assert "\x1b" not in plain  # past rich's own styling, nothing
    for written in ("u2[blink]", "[bold red]boom[/bold red]", "[reverse]r", "x\\x1b[31m", "ok\\x1b[2J"):
        assert written in plain, written


# --------------------------------------------------------------------------- generic constructs only


#: The names the client may share with a pack's methods, because the engine or the specification defines them for
#: every method, each with its reason.
GENERIC = {
    "user": "the specification's default role",
    "request": "the engine's field for a call's request",
    "delivery": "the engine's event kind for a deliverable",
}


def pack_names() -> dict[str, set[str]]:
    """Every method, role, integration, system, operation, stage and expectation that a pack's methods declare, each
    with what declares it: read through the boundary check's list of packs, so that this test names none."""
    sys.path.insert(0, str(ROOT / "tools"))
    import check_boundary

    names: dict[str, set[str]] = {}

    def add(name, what):
        names.setdefault(str(name), set()).add(what)

    for pack in check_boundary.packs(ROOT, []):
        index = yaml.safe_load((pack["root"] / "index.yaml").read_text())
        for path in sorted((pack["root"] / index["methods"]).glob("*/method.yaml")):
            method = yaml.safe_load(path.read_text())
            add(method["method"], "method")
            for role in method.get("roles") or {}:
                add(role, "role")
            for name, integration in (method.get("integrations") or {}).items():
                add(name, "integration")
                add(integration.get("system"), "system")
                for operation in [*(integration.get("read") or []), *(integration.get("act") or [])]:
                    add(operation, "operation")
            for name, stage in (method.get("stages") or {}).items():
                add(name, "stage")
                for expectation in stage.get("establish") or {}:
                    add(expectation, "expectation")
    return names


def client_words(path: Path) -> set[str]:
    """What a client module could key on: every word of its strings but its docstrings, and every name it defines."""
    tree = ast.parse(path.read_text())
    docstrings = {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
        and node.body
        and isinstance(node.body[0], ast.Expr)
        and isinstance(node.body[0].value, ast.Constant)
    }
    words = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
            words |= set(re.findall(r"\w+", node.value))
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            words.add(node.name)
    return words


def test_the_client_names_no_packs_method_stage_role_or_system_and_imports_no_pack():
    names = pack_names()
    assert {"method", "stage", "role", "system"} <= set().union(*names.values())  # the packs were read
    for path in sorted(CLIENT.glob("*.py")):
        named = {word: names[word] for word in client_words(path) if word in names and word not in GENERIC}
        assert named == {}, f"{path.name} names {named}"
        tree = ast.parse(path.read_text())
        imported = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        imported |= {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
        for module in imported:
            parts = module.split(".")
            assert not {"packs", "demo", "eval", "evaluation", "kernel", "host"} & set(parts), (path.name, module)
    assert all(GENERIC.values())
