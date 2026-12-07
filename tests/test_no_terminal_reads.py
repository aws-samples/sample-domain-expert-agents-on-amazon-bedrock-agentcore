"""No test can block on the terminal (tests/conftest.py): an unscripted read fails at once, whatever reads it."""

import getpass
import sys
import time

import pytest

from workflow_kernel.client import __main__ as cli
from workflow_kernel.client.signin import Session

# The guard's error is matched by its words: importing it from a conftest would clash with the other conftests.


def test_an_unscripted_read_of_the_terminal_fails_at_once():
    started = time.monotonic()
    with pytest.raises(AssertionError, match="read the terminal"):
        input("> ")
    with pytest.raises(AssertionError, match="read the terminal"):
        getpass.getpass("password: ")
    with pytest.raises(AssertionError, match="read the terminal"):
        Session(object(), "client", "ada").prompt("password for ada: ")  # the sign-in's own default prompt
    assert sys.stdin.read() == ""  # standard input is empty, never the runner's
    assert time.monotonic() - started < 1


def test_the_clients_loop_ends_at_once_on_an_unscripted_read():
    with pytest.raises(AssertionError, match="read the terminal"):
        next(cli.lines())


def test_a_test_that_runs_past_its_limit_fails_where_it_waits():
    """The limit's alarm is armed for every test, and when it fires it fails the test inside a blocking wait."""
    import signal
    import threading

    assert 0 < signal.alarm(0) <= 120  # armed for this test (and disarmed here, to be fired at once below)
    signal.setitimer(signal.ITIMER_REAL, 0.2)
    started = time.monotonic()
    with pytest.raises(AssertionError, match="ran past its 120-second limit"):
        threading.Event().wait(30)  # a wait that would never end
    assert time.monotonic() - started < 5
