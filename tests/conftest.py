"""Every test runs with the terminal closed: input() and getpass raise at once, and standard input is empty. A test that
needs a member's input scripts it (monkeypatching builtins.input, or giving a Session its prompt), so a missing step
fails fast instead of waiting for a line that never comes.

And every test has a time limit, PER_TEST seconds: past it, an alarm fails the test where it waits, with its traceback,
so a test that would hang (a server never answering, a stream never ending) fails instead."""

import getpass
import io
import signal
import sys

import pytest


class TerminalRead(AssertionError):
    """A test read the terminal without scripting it."""


def _closed(prompt: str = "", *args, **kwargs) -> str:
    raise TerminalRead(f"a test read the terminal ({prompt.strip() or 'no prompt'}); script its input")


#: Each test's time limit, in seconds: far above the slowest test's normal time.
PER_TEST = 120


class TestTimedOut(AssertionError):
    """A test ran past its time limit."""


def _alarm(signum, frame):
    raise TestTimedOut(f"the test ran past its {PER_TEST}-second limit")


@pytest.fixture(autouse=True)
def time_limit():
    previous = signal.signal(signal.SIGALRM, _alarm)
    signal.alarm(PER_TEST)
    try:
        yield
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)


@pytest.fixture(autouse=True)
def no_terminal(monkeypatch):
    monkeypatch.setattr("builtins.input", _closed)
    monkeypatch.setattr(getpass, "getpass", _closed)
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
