"""The terminal client's screen, on the rich library's public API (docs/architecture/host.md, 7).

Everything the host relays (the agent's text, members' messages, names, ids, reasons, requests, results) is untrusted.
It reaches the screen only through `shown`, which escapes its control characters (render.safe), and only inside rich
Text objects, never as markup, so "[bold red]" or "[link=…]" in it is shown as written. The agent's reply is rendered
as Markdown with hyperlinks off, so a link shows the address it really goes to. Nothing relayed can drive the screen.

A streamed reply is shown live: rich Live holds the step's text as Markdown, parsed again at most once every
RENDER_EVERY seconds however many deltas come (a long reply would otherwise be parsed once a delta), and the reply is
rendered once more, whole, from the act's done. A step that ends in tool calls leaves its text as a dim italic working
note. Keep-alives show how long the agent has been at work.

A turn's events are condensed by default (condense.py): one summary line per stage, then what is shown in full, then a
one-line reminder of each stage and call still awaiting an answer from an earlier turn. A stage put up for confirmation
comes with its review table. Verbose, every event is its own line (`change`), as `/show changes` shows the last turn's.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Iterable
from collections.abc import Set as AbstractSet
from typing import Any

from rich.console import Console, Group, RenderableType
from rich.live import Live
from rich.markdown import Markdown
from rich.panel import Panel
from rich.rule import Rule
from rich.table import Table
from rich.text import Text

from .condense import answered, condense, review
from .render import Awaiting, safe, shown

#: The least time between two Markdown parses of a streaming reply, in seconds.
RENDER_EVERY = 0.1


def text(value: Any, style: str = "") -> Text:
    """A relayed value as a rich Text: inert, and never parsed as markup."""
    return Text(shown(value), style=style)


def _json(value: Any) -> Text:
    return Text(safe(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2)))


def _cites(evidence: Any) -> str:
    """A claim's evidence, counted by sort (message, quote, pointer): what it cites, not the citations themselves."""
    sorts = [next(iter(e)) for e in evidence if isinstance(e, dict) and e] if isinstance(evidence, list) else []
    if not sorts:
        return "no citation"
    return "cites " + ", ".join(f"{sorts.count(s)} {shown(s)}" for s in dict.fromkeys(sorts))


def _size(value: Any) -> int:
    return len(value) if isinstance(value, (list, dict)) else (0 if value in (None, "", 0) else 1)


def change(event: dict, seq: bool = True) -> RenderableType | None:
    """An event as a compact record change: a line, or a Panel for a call; None for one shown elsewhere or not at all
    (the agent's own message is its reply, shown as such; a contract is the method's, not a change of the record).
    The line starts with the event's seq unless `seq` is false."""
    kind, d = shown(event.get("kind", "")), event.get("data") or {}
    at = (f"[{shown(event.get('seq'))}] ", "dim") if seq else ("", "")

    def line(*parts: Any, style: str = "") -> Text:
        return Text.assemble(at, *parts, style=style)

    def by(member: Any) -> Text:
        return text(member, "cyan")

    def reason() -> list:
        return [": ", text(d["reason"])] if d.get("reason") else []

    if kind == "message.posted":
        return None if d.get("agent") == "yes" else line(by(d.get("member")), ": ", text(d.get("text", "")))
    if kind == "claim.established":
        value = [" = ", text(d["value"])] if d.get("value") is not None else []
        reading = [" (", text(d["reading"]), ")"] if d.get("reading") else []
        cites = (f" · {_cites(d.get('evidence'))}", "dim")
        return line("claim ", text(d.get("claim"), "bold"), " ", text(d.get("state"), "green"), *value, *reading, cites)
    if kind == "claim.retracted":
        return line("claim ", text(d.get("claim"), "bold"), " retracted")
    if kind == "question.raised":
        q = text(d.get("question"), "bold")
        return line(("? ", "yellow"), q, " for ", text(d.get("owner"), "yellow"), ": ", text(d.get("text", "")))
    if kind == "question.proposed":
        return line("? ", text(d.get("question"), "bold"), " an answer proposed")
    if kind == "question.closed":
        return line("? ", text(d.get("question"), "bold"), " closed")
    if kind == "focus.changed":
        return line("→ focus on ", text(d.get("stage") or "nothing", "bold"))
    if kind == "stage.presented":
        return line(("◆ ", "magenta"), "stage ", text(d.get("stage"), "bold"), " presented for confirmation")
    if kind in ("stage.confirmed", "stage.declined"):
        verb = "confirmed" if kind == "stage.confirmed" else "declined"
        return line("◆ stage ", text(d.get("stage"), "bold"), f" {verb} by ", by(d.get("member")), *reason())
    if kind == "call.held":
        title = Text.assemble("held for approval: ", text(d.get("call"), "bold"), " · ", _operation(d))
        return Panel(_json(d.get("request", {})), title=title, title_align="left", border_style="yellow", expand=False)
    if kind in ("call.approved", "call.refused"):
        verb = "approved" if kind == "call.approved" else "refused"
        return line("call ", text(d.get("call"), "bold"), f" {verb} by ", by(d.get("member")), *reason())
    if kind == "call.recorded":
        outcome = ("failed", "red") if d.get("failed") == "yes" else ("ok", "green")
        title = Text.assemble(_operation(d), " → ", text(d.get("result"), "bold"), " ", outcome)
        hint = Text.assemble(("/show ", "dim"), text(d.get("result"), "dim"), (" for its result", "dim"))
        body = Group(_json(d.get("request", {})), hint)
        return Panel(body, title=title, title_align="left", border_style="blue", expand=False)
    if kind == "delivery":
        stamp = _stamp(d)
        counts = ", ".join(f"{shown(k)} {_size(v)}" for k, v in stamp.items())
        revision = [" revision ", text(d.get("revision"), "bold")]
        return line(("■ delivered ", "green"), text(d.get("method"), "bold"), *revision, (f" · {counts}", "dim"))
    if kind == "document.added":
        return line(by(d.get("by")), " brought document ", text(d.get("document"), "bold"))
    if kind == "case.opened":
        return line("case opened by ", text(d.get("admin")), style="dim")
    if kind == "case.handed_over":
        return line("case handed over to ", text(d.get("to")), style="dim")
    if kind == "method.joined":
        return line("method ", text(d.get("method")), " joined", style="dim")
    if kind in ("member.bound", "member.unbound"):
        verb = " bound to " if kind == "member.bound" else " unbound from "
        return line(text(d.get("member")), verb, text(d.get("role")), style="dim")
    if kind == "contract.recorded":
        return None
    return line(Text(kind, style="dim"))


def _stamp(d: dict) -> dict:
    stamp = d.get("stamp")
    return stamp if isinstance(stamp, dict) else {}


def _operation(d: dict) -> Text:
    return text(f"{shown(d.get('integration'))}.{shown(d.get('operation'))}", "bold")


def _confirm_hint(stage: Any) -> Text:
    return Text(f"/confirm {shown(stage)} | /decline {shown(stage)} [reason]", style="dim")


def _approve_hint(call: Any) -> Text:
    return Text(f"/approve {shown(call)} | /refuse {shown(call)} [reason]", style="dim")


def _stamp_panel(d: dict) -> Panel:
    """A delivery's stamp, in full: each list with its count and its items."""
    stamp = _stamp(d)
    rows = [Text.assemble(text(k, "bold"), f" {_size(v)}: ", text(v)) for k, v in stamp.items()]
    title = Text.assemble("deliverable ", text(d.get("method"), "bold"), " · revision ", text(d.get("revision")))
    body = Group(*rows) if rows else Text("no stamp")
    return Panel(body, title=title, title_align="left", border_style="green", expand=False)


class View:
    """What the member sees, on one rich Console."""

    def __init__(self, console: Console | None = None, verbose: bool = False):
        self.console = console or Console(highlight=False, emoji=False)
        self.renders = 0  # Markdown parses of streamed text, counted
        self.verbose = verbose  # every event its own line, as `change` shows it

    def streamed(self, events: Iterable[dict], clock: Callable[[], float] = time.monotonic) -> dict | None:
        """A streamed act shown live: its text as it is written, each step that ends in tool calls left as a working
        note. The act's done or error, which ends it; None if the stream ended without one (it was cut)."""
        started, written, last = clock(), "", None
        with Live(Text("working…", style="dim"), console=self.console, transient=True, refresh_per_second=8) as live:
            for event in events:
                kind = event.get("type")
                if kind == "text":
                    written += shown(event.get("delta", ""))
                    now = clock()
                    if last is None or now - last >= RENDER_EVERY:
                        live.update(Markdown(safe(written), hyperlinks=False))
                        self.renders += 1
                        last = now
                elif kind == "step":
                    if event.get("calls") and written.strip():
                        self.note(written)
                    written, last = "", None
                    live.update(Text("working…", style="dim"))
                elif kind == "keepalive" and not written:
                    live.update(Text(f"working… {clock() - started:.0f} s", style="dim"))
                elif kind in ("done", "error"):
                    return event
        return None

    def note(self, words: str) -> None:
        """Text the agent wrote before its tool calls: a working note, so that the reply stands out."""
        self.console.print(text(words.strip(), "dim italic"))

    def header(self, case_id: str, user: str) -> None:
        title = Text.assemble("case ", text(case_id, "bold"), " · signed in as ", text(user, "cyan"))
        self.console.print(Rule(title))

    def resume(self, command: str) -> None:
        """A copyable line: never wrapped, so a copy of it runs."""
        self.console.print(Text.assemble(("resume this case with: ", "dim"), text(command)), soft_wrap=True)

    def reply(self, words: str) -> None:
        self.console.print(Markdown(safe(words), hyperlinks=False))

    def changes(self, events: Iterable[dict]) -> None:
        for event in events:
            rendered = change(event)
            if rendered is not None:
                self.console.print(rendered)

    def awaiting(self, open_: Awaiting) -> None:
        """Verbose: every stage and call awaiting an answer, a call with its request."""
        for stage in sorted(open_.stages):
            how = _confirm_hint(stage)
            self.console.print(Text.assemble(("awaiting ", "magenta"), "stage ", text(stage, "bold"), ": ", how))
        for call, held in sorted(open_.calls.items()):
            title = Text.assemble(("awaiting ", "yellow"), "call ", text(call, "bold"), " · ", _operation(held))
            request = _json(held.get("request", {}))
            self.console.print(
                Panel(Group(request, _approve_hint(call)), title=title, title_align="left", border_style="yellow")
            )

    def condensed(self, fresh: list[dict], seen: list[dict], own: AbstractSet[int] = frozenset()) -> None:
        """A turn's events by default: a summary line per stage, then each event shown in full (a stage put up for
        confirmation with its review table, a held call with its request), in journal order. A stage or a call that a
        later event of the same batch answers is shown without its review table or the hints that ask for an answer:
        it no longer awaits anyone."""
        lines, full = condense(fresh, seen, own)
        done = answered(fresh)
        for line in lines:
            self.console.print(Text.assemble(text(line.stage, "bold"), " · ", Text(line.tail())))
        for event in full:
            kind, d = event.get("kind"), event.get("data") or {}
            if kind == "call.held":
                self.held(d, "held for approval: ", hint=event.get("seq") not in done)
            elif kind == "stage.presented":
                self.console.print(change(event, seq=False))
                if event.get("seq") not in done:
                    self.review(shown(d.get("stage")), seen)
                    self.console.print(_confirm_hint(d.get("stage")))
            elif kind == "delivery":
                self.console.print(change(event, seq=False))
                self.console.print(_stamp_panel(d))
            else:
                rendered = change(event, seq=False)
                if rendered is not None:
                    self.console.print(rendered)

    def reminders(self, open_: Awaiting, fresh: list[dict]) -> None:
        """By default: one line for each stage and call that has awaited an answer since an earlier turn (one put up in
        this turn is shown in full above)."""
        now = {
            (e.get("kind"), shown((e.get("data") or {}).get("stage" if e.get("kind") == "stage.presented" else "call")))
            for e in fresh
            if e.get("kind") in ("stage.presented", "call.held")
        }
        for stage in sorted(open_.stages):
            if ("stage.presented", stage) not in now:
                how = _confirm_hint(stage)
                self.console.print(Text.assemble(("awaiting ", "magenta"), "stage ", text(stage, "bold"), ": ", how))
        for call, held in sorted(open_.calls.items()):
            if ("call.held", call) not in now:
                title = Text.assemble(("awaiting ", "yellow"), "call ", text(call, "bold"), " · ", _operation(held))
                self.console.print(Text.assemble(title, ": ", _approve_hint(call)))

    def held(self, d: dict, label: str = "call ", hint: bool = True) -> None:
        """A held call's exact request, in full, with how to answer it unless it has been answered."""
        title = Text.assemble(label, text(d.get("call"), "bold"), " · ", _operation(d))
        body = Group(_json(d.get("request", {})), _approve_hint(d.get("call"))) if hint else _json(d.get("request", {}))
        self.console.print(Panel(body, title=title, title_align="left", border_style="yellow", expand=False))

    def review(self, stage: str, seen: list[dict]) -> None:
        """A stage's review table: each claim, its state, its value whole (wrapped, never cut) and what it cites, as
        the events this run has received have them."""
        rows = review(stage, seen)
        if not rows:
            self.console.print(Text.assemble("no claims recorded for ", text(stage, "bold"), style="dim"))
            return
        table = Table(title=Text.assemble("review: ", text(stage, "bold")), expand=False, show_lines=True)
        table.add_column("claim", no_wrap=False)
        table.add_column("state")
        table.add_column("value", overflow="fold")
        table.add_column("cites", overflow="fold")
        for row in rows:
            table.add_row(
                text(row.name, "bold"), text(row.state), text(row.value), text("\n".join(row.cites) or "no citation")
            )
        self.console.print(table)

    def approving(self, call: str, held: dict) -> None:
        """The exact request an approval lets through, shown as the approval goes out."""
        title = Text.assemble(("approving ", "bold yellow"), text(call, "bold"), " · ", _operation(held))
        self.console.print(
            Panel(_json(held.get("request", {})), title=title, title_align="left", border_style="yellow")
        )

    def result(self, d: dict) -> None:
        """A recorded call's result, shown when asked for."""
        failed = d.get("failed") == "yes"
        body = text(d.get("error"), "red") if failed else _json(d.get("response"))
        title = Text.assemble("result ", text(d.get("result"), "bold"), " · ", _operation(d))
        self.console.print(Panel(body, title=title, title_align="left", border_style="red" if failed else "blue"))

    def refusal(self, reasons: Iterable[Any]) -> None:
        self.console.print(Text.assemble(("refused: ", "bold red"), text("; ".join(shown(r) for r in reasons), "red")))

    def stopped(self, reasons: Iterable[Any]) -> None:
        """An act applied whose turn the host stopped early (its cap): what it recorded stands."""
        why = text("; ".join(shown(r) for r in reasons), "yellow")
        self.console.print(
            Text.assemble(
                ("stopped: ", "bold yellow"), why, " — what the agent recorded stands; your next act carries on"
            )
        )

    def problem(self, what: Any, then: str) -> None:
        """An error, and what to do next."""
        self.console.print(Text.assemble(text(what, "red"), " — ", then))

    def usage(self, seconds: float, tokens: Any = None) -> None:
        """The turn's time, and its tokens when the host gives them: in (and the share of it read from the cache), out."""
        parts = [f"{seconds:.1f} s"]
        if isinstance(tokens, dict):
            counts = {k: v if isinstance(v, int) and v >= 0 else 0 for k, v in tokens.items()}
            given = counts.get("input", 0) + counts.get("cache_read", 0) + counts.get("cache_write", 0)
            cached = f" ({counts.get('cache_read', 0) * 100 // given}% cached)" if given else ""
            parts += [f"{given:,} tokens in{cached}", f"{counts.get('output', 0):,} out"]
        self.console.print(Text(" · ".join(parts), style="dim"))

    def relayed(self, words: Any) -> None:
        """Text the host relays as it is (the read view): inert, not Markdown."""
        self.console.print(text(words))

    def plain(self, words: str) -> None:
        self.console.print(Text(safe(words)))

    def status(self, events: list[dict], open_: Awaiting, computed: Any = None) -> None:
        """The case as this run's events have it: stages, open questions by role, held calls, each deliverable's latest
        revision and its stamp. With the stage states the host last computed (a streamed act's done), the stages are
        those: stale among them, and the roles each waits on."""
        stages: dict[str, str] = {}
        questions: dict[str, dict] = {}
        deliveries: dict[str, dict] = {}
        focus = None
        for event in events:
            kind, d = event.get("kind"), event.get("data") or {}
            if kind == "focus.changed":
                focus = shown(d["stage"]) if d.get("stage") else None
                if focus:
                    stages.setdefault(focus, "in work")
            elif kind == "stage.presented":
                stages[shown(d.get("stage"))] = "presented"
            elif kind in ("stage.confirmed", "stage.declined"):
                stages[shown(d.get("stage"))] = "confirmed" if kind == "stage.confirmed" else "declined"
            elif kind == "question.raised":
                questions[shown(d.get("question"))] = {
                    "owner": shown(d.get("owner")),
                    "text": d.get("text", ""),
                    "state": "open",
                }
            elif kind == "question.proposed" and shown(d.get("question")) in questions:
                questions[shown(d.get("question"))]["state"] = "answer proposed"
            elif kind == "question.closed":
                questions.pop(shown(d.get("question")), None)
            elif kind == "delivery":
                deliveries[shown(d.get("method"))] = d
        if isinstance(computed, dict) and computed:
            table = Table(title=Text("stages, as the record computes them"), expand=False)
            for column in ("stage", "state", "waits on"):
                table.add_column(column)
            for stage, d in sorted(computed.items(), key=lambda item: shown(item[0])):
                d = d if isinstance(d, dict) else {}
                state = shown(d.get("state"))
                roles = (
                    ", ".join(shown(r) for r in d.get("waits_on", [])) if isinstance(d.get("waits_on"), list) else ""
                )
                table.add_row(text(stage, "bold"), Text(state, style="red" if state == "stale" else ""), Text(roles))
            self.console.print(table)
        elif stages:
            table = Table(title=Text("stages"), expand=False)
            for column in ("stage", "state"):
                table.add_column(column)
            for stage, state in sorted(stages.items()):
                table.add_row(Text(stage, style="bold"), Text(state + (" · focus" if stage == focus else "")))
            self.console.print(table)
        if questions:
            table = Table(title=Text("open questions, by role"), expand=False)
            for column in ("role", "question", "state", "asks"):
                table.add_column(column)
            for qid, q in sorted(questions.items(), key=lambda item: (item[1]["owner"], item[0])):
                table.add_row(Text(q["owner"], style="yellow"), Text(qid), Text(q["state"]), text(q["text"]))
            self.console.print(table)
        if open_.calls:
            table = Table(title=Text("held calls"), expand=False)
            for column in ("call", "operation", "request"):
                table.add_column(column)
            for call, held in sorted(open_.calls.items()):
                table.add_row(text(call, "bold"), _operation(held), text(held.get("request", {})))
            self.console.print(table)
        for method in sorted(deliveries):
            self.console.print(_stamp_panel(deliveries[method]))
        for stage in sorted(open_.stages):
            self.review(stage, events)
        if not (stages or computed or questions or open_.calls or deliveries):
            self.console.print(Text("nothing recorded yet", style="dim"))
