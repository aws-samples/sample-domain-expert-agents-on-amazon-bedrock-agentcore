"""workflow-kernel-client: the terminal client (docs/architecture/host.md, 7).

A deployed host:  workflow-kernel-client --runtime-arn ARN --region R --client-id ID --user NAME (--case ID | --new)
The local host:   workflow-kernel-client --local PORT --region R --client-id ID --user NAME (--case ID | --new)

The user always signs in to the pool, whichever host: both take the same tokens, verified the same way.

The client signs in before anything else, so a refused sign-in stops it at once. The password, a first sign-in's
new password and a TOTP code are asked for at a no-echo prompt; none is ever an argument or an environment variable.
Lines are read from standard input: a plain line is a message, an action starts with a slash, and `/help` lists them.
With --verbose, every event of the record is shown as its own line. Ctrl-C stops the client as `/quit` does, with
exit status 130 (INTERRUPTED). However the client stops (quit, Ctrl-C, the end of input, a fault), the user is signed
out: the refresh token is revoked at the pool; and the last line is the command that resumes the case.
"""

from __future__ import annotations

import argparse
import shlex
import sys
import uuid
from collections.abc import Iterator

from .signin import Session, SignInError, cognito_client
from .terminal import Terminal
from .transport import CASE, AgentCoreTransport, LocalTransport
from .view import View

#: The exit status after Ctrl-C, as a shell reports a process stopped by SIGINT.
INTERRUPTED = 130


def lines(prompt: str = "> ") -> Iterator[str]:
    while True:
        try:
            yield input(prompt)
        except EOFError:
            return


def resume_command(args: argparse.Namespace, case_id: str) -> str:
    """The command line that comes back to this case: the same host and pool, the case by its id."""
    where = ["--local", str(args.local)] if args.local is not None else ["--runtime-arn", args.runtime_arn]
    pool = ["--region", args.region, "--client-id", args.client_id, "--user", args.user]
    return shlex.join(["workflow-kernel-client", *where, *pool, "--case", case_id])


def main(argv: list[str] | None = None, *, view: View | None = None) -> int:
    parser = argparse.ArgumentParser(prog="workflow-kernel-client", description=__doc__.split("\n\n")[0])
    where = parser.add_mutually_exclusive_group(required=True)
    where.add_argument("--local", type=int, metavar="PORT", help="the local host on 127.0.0.1:PORT")
    where.add_argument("--runtime-arn", help="a deployed host: its AgentCore runtime's ARN")
    parser.add_argument("--region", required=True, help="the region of the pool (and of the runtime)")
    parser.add_argument("--client-id", required=True, help="the user pool's app client id")
    parser.add_argument("--user", required=True, help="the pool user's name")
    case = parser.add_mutually_exclusive_group(required=True)
    case.add_argument("--case", help="the case's id, case-<uuid>")
    case.add_argument("--new", action="store_true", help="a new case id (open the case with `/open`)")
    parser.add_argument("--verbose", action="store_true", help="every event of the record as its own line")
    args = parser.parse_args(argv)
    case_id = f"case-{uuid.uuid4()}" if args.new else args.case
    if not CASE.match(case_id):
        parser.error("a case id is case-<uuid>")
    transport = (
        LocalTransport(port=args.local) if args.local is not None else AgentCoreTransport(args.region, args.runtime_arn)
    )
    view = view or View()
    view.verbose = view.verbose or args.verbose
    session = Session(cognito_client(args.region), args.client_id, args.user)
    terminal = Terminal(transport, case_id, session.access_token, generation=lambda: session.generation, view=view)
    try:
        try:
            session.access_token()  # signed in first: a refused sign-in stops the client before any act
        except SignInError as error:
            view.problem(f"sign-in refused: {error}", "check the user name and password, then run the client again")
            return 1
        view.header(case_id, args.user)
        return terminal.run(lines(), resume=not args.new)
    except KeyboardInterrupt:  # Ctrl-C at a prompt or during an act: the client stops, as on quit
        view.plain("\ninterrupted")
        return INTERRUPTED
    finally:  # on quit, on Ctrl-C, at the end of input, on a fault: the refresh token is revoked
        failed = session.sign_out()
        view.plain(f"signed out; the pool did not revoke the refresh token ({failed})" if failed else "signed out")
        view.resume(resume_command(args, case_id))


if __name__ == "__main__":
    sys.exit(main())
