"""The client's side of a streamed act (transport.events, view.streamed, terminal.turn): server-sent events read as they
arrive and decoded safely; the reply shown live, its re-render throttled, notes left for steps with tool calls; the
act's done handled as a JSON answer; a cut stream reported and followed by the events, never by a second send."""

import http.server
import io
import re
import threading
import uuid

import pytest
from rich.console import Console

from workflow_kernel.client.terminal import Terminal
from workflow_kernel.client.transport import LocalTransport, Reply, events
from workflow_kernel.client.view import RENDER_EVERY, View

CASE = f"case-{uuid.uuid4()}"
TOKEN = "access-token-SECRET-0000"


class Screen(View):
    def __init__(self, **console):
        self.file = io.StringIO()
        options = {"color_system": None, "highlight": False, "emoji": False, "width": 200, **console}
        super().__init__(Console(file=self.file, **options))

    def text(self):
        return self.file.getvalue()

    def lines(self):
        return [line.rstrip() for line in self.text().splitlines() if line.strip()]


def sse(*values) -> bytes:
    import json

    return b"".join(b"data: " + json.dumps(v, ensure_ascii=False).encode() + b"\n\n" for v in values)


# --------------------------------------------------------------------------- reading the stream


def test_events_are_whole_however_the_bytes_are_split():
    body = sse({"type": "text", "step": 1, "delta": "café 🙂 — ü"}, {"type": "done", "ok": True, "reply": "é"})
    whole = list(events([body]))
    assert whole[0]["delta"] == "café 🙂 — ü" and whole[1]["type"] == "done"
    for cut in range(1, len(body)):  # every byte boundary, a 4-byte character's middle among them
        assert list(events([body[:cut], body[cut:]])) == whole, cut
    assert list(events([bytes([b]) for b in body])) == whole  # one byte a read


def test_every_line_end_is_read_and_comments_and_other_fields_are_skipped():
    for end in (b"\r\n", b"\n", b"\r"):
        body = (
            b": a comment"
            + end
            + b"event: x"
            + end
            + b'data: {"type": "text",'
            + end
            + b'data: "delta": "a"}'
            + end
            + end
        )
        for cut in range(1, len(body)):
            assert list(events([body[:cut], body[cut:]])) == [{"type": "text", "delta": "a"}], (end, cut)


def test_a_value_that_is_not_a_typed_object_is_an_error_and_a_failed_read_ends_the_events():
    assert list(events([b"data: not json\n\n"])) == [
        {"type": "error", "reason": "the host sent an event that is not a typed JSON object"}
    ]
    assert list(events([b'data: {"no": "type"}\n\n']))[0]["type"] == "error"

    def broken():
        yield sse({"type": "text", "step": 1, "delta": "a"})
        raise ConnectionResetError("reset")

    assert list(events(broken())) == [{"type": "text", "step": 1, "delta": "a"}]  # cut: no end


class Streaming(http.server.BaseHTTPRequestHandler):
    """Answers every POST with an event stream whose header names no charset, in chunks split inside a character."""

    posts: list = []
    body = sse({"type": "text", "step": 1, "delta": "naïve 🙂"}, {"type": "done", "ok": True, "reply": "naïve 🙂"})

    def do_POST(self):
        Streaming.posts.append(self.rfile.read(int(self.headers["Content-Length"])))
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")  # no charset
        self.end_headers()
        split = self.body.index("🙂".encode()) + 2
        for part in (self.body[:split], self.body[split:]):
            self.wfile.write(part)
            self.wfile.flush()

    def log_message(self, *args):
        pass


@pytest.fixture
def streaming_server():
    Streaming.posts = []
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Streaming)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server.server_address[1]
    server.shutdown()


def test_a_stream_without_a_charset_is_read_as_utf8_and_an_act_is_sent_once(streaming_server):
    transport = LocalTransport(port=streaming_server)
    reply = transport.invoke("s-" + "a" * 64, {"act": "post", "text": "hi", "case": CASE}, TOKEN)
    assert reply.status == 200 and reply.body == {}
    assert [e.get("delta") or e.get("reply") for e in reply.events] == ["naïve 🙂", "naïve 🙂"]
    assert len(Streaming.posts) == 1


def test_a_refusal_sent_as_a_stream_is_read_whole_as_a_refusal():
    def send(request, timeout):
        return 502, "text/event-stream", iter([b"bad ", b"gateway"])

    transport = LocalTransport(port=8080, send=send)
    reply = transport.invoke("s-" + "a" * 64, {"act": "post", "text": "hi", "case": CASE}, TOKEN)
    assert reply.events is None and reply.body == {"ok": False, "reasons": ["answered 502: bad gateway"]}


# --------------------------------------------------------------------------- showing the stream


class Host:
    """A stand-in transport: each turning act answered by the next scripted stream; events answered from a journal."""

    def __init__(self, *streams, journal=()):
        self.streams, self.journal, self.sent = list(streams), list(journal), []

    def invoke(self, session, act, token):
        self.sent.append(act)
        if act["act"] == "events":
            return Reply(200, {"ok": True, "events": [e for e in self.journal if e["seq"] > act["since"]]})
        return Reply(200, {}, iter(self.streams.pop(0)))


def done(reply="", **more):
    return {"type": "done", "ok": True, "reasons": [], "events": [], "head": 0, "reply": reply, **more}


def terminal(host, screen, clock=None):
    times = iter(clock or [float(i) for i in range(1000)])
    return Terminal(host, CASE, lambda: TOKEN, view=screen, monotonic=lambda: next(times))


def test_a_streamed_turn_leaves_its_notes_then_shows_the_reply_whole_and_its_tokens():
    now = [0.0]

    def stream():
        yield {"type": "text", "step": 1, "delta": "Let me "}
        yield {"type": "text", "step": 1, "delta": "look it up."}
        yield {"type": "step", "step": 1, "calls": 2}
        yield {"type": "keepalive"}
        yield {"type": "text", "step": 2, "delta": "The date is **settled**."}
        yield {"type": "step", "step": 2, "calls": 0}
        now[0] = 3.25  # the act's time, when its done arrives
        yield done("The date is **settled**.", reply_step=2, usage={"input": 13, "output": 9, "cache_read": 7})

    screen = Screen()
    host = Host(stream())
    t = Terminal(host, CASE, lambda: TOKEN, view=screen, monotonic=lambda: now[0])
    assert t.handle("say go")
    shown = screen.lines()
    assert shown.index("Let me look it up.") < shown.index("The date is settled.")  # the note, then the reply
    assert "**" not in screen.text()  # the reply as Markdown
    assert shown[-1] == "3.2 s · 20 tokens in (35% cached) · 9 out"
    assert [a["act"] for a in host.sent] == ["post", "events"]


def test_a_cut_stream_is_reported_then_the_events_shown_and_the_act_never_sent_again():
    journal = [{"seq": 1, "kind": "message.posted", "at": "t", "data": {"member": "u1", "text": "go"}}]
    host = Host([{"type": "text", "step": 1, "delta": "half a"}], journal=journal)
    screen = Screen()
    assert terminal(host, screen).handle("say go")
    shown = screen.lines()
    assert "the stream was cut before the act's end — the act may have stopped where it was; its events follow" in shown
    assert "u1: go" in shown  # no done, so no act's own message: the member's message is shown whole
    assert [a["act"] for a in host.sent] == ["post", "events"]  # one send of the act, then the events


def test_a_streamed_fault_is_one_red_line_with_what_to_do():
    host = Host([{"type": "error", "reason": "the host failed during the act; `events` shows what it committed"}])
    screen = Screen()
    terminal(host, screen).handle("say go")
    assert "refused: the host failed during the act; `events` shows what it committed" in screen.lines()


def test_the_stage_states_of_a_done_are_what_status_shows_stale_among_them():
    stages = {"m.a": {"state": "stale", "waits_on": ["user"]}, "m.b": {"state": "waiting", "waits_on": []}}
    host = Host([done("ok", stages=stages)])
    screen = Screen()
    t = terminal(host, screen)
    t.handle("say go")
    t.handle("/status")
    status = screen.text()
    assert re.search(r"m\.a\s*│\s*stale\s*│\s*user", status) and re.search(r"m\.b\s*│\s*waiting", status)


def test_a_long_streamed_reply_is_parsed_at_most_once_per_interval():
    deltas = [{"type": "text", "step": 1, "delta": f"w{i} "} for i in range(20_000)]
    reply = "".join(d["delta"] for d in deltas)
    clock = iter([i * 0.001 for i in range(100_000)])  # a millisecond between deltas: 20 s in all
    screen = Screen()
    end = screen.streamed([*deltas, {"type": "step", "step": 1, "calls": 0}, done(reply)], clock=lambda: next(clock))
    assert end is not None and end["reply"] == reply
    assert screen.renders <= 20 / RENDER_EVERY + 1  # 201 parses, not 20 000


def test_streamed_text_is_as_inert_as_any_relayed_text():
    hostile = "ok\x1b[2J\x1b]8;;http://x\x07link\x1b]8;;\x07 [bold red]boom[/bold red] [docs](https://evil.example/x)"
    stream = [
        {"type": "text", "step": 1, "delta": hostile},
        {"type": "step", "step": 1, "calls": 1},
        {"type": "text", "step": 2, "delta": hostile},
        done(hostile),
    ]
    screen = Screen(force_terminal=True, color_system="truecolor")
    terminal(Host(stream), screen).handle("say go")
    shown = screen.text()
    assert "\x1b]" not in shown and "\x07" not in shown
    plain = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", shown)  # rich's own styling and cursor codes, and nothing else
    assert "\x1b" not in plain
    assert "[bold red]boom[/bold red]" in plain and "docs (https://evil.example/x)" in plain
    assert "\\x1b[2J" in plain


def test_ctrl_c_during_a_stream_leaves_the_live_view_cleanly():
    def stream():
        yield {"type": "text", "step": 1, "delta": "half"}
        raise KeyboardInterrupt

    screen = Screen()
    with pytest.raises(KeyboardInterrupt):
        screen.streamed(stream())
    assert screen.console._live_stack == []  # no Live left running: the prompt and the shell get the screen back


def test_a_reader_that_stops_closes_the_connection_at_once():
    """Ctrl-C, or a reader done with the stream: the source is closed then, so the host sees the caller go at once."""
    closed = []

    def source():
        try:
            yield sse({"type": "text", "step": 1, "delta": "a"}, {"type": "text", "step": 1, "delta": "b"})
            yield sse({"type": "done", "ok": True})
        finally:
            closed.append(True)

    chunks = source()  # held here too, as a caller may: only the reader's own close can end it now
    reader = events(chunks)
    assert next(reader)["delta"] == "a"
    reader.close()
    assert closed == [True]  # closed by the reader at once, not by the garbage collector some time later
