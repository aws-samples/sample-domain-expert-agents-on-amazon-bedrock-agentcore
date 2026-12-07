"""Provision a person for the service host (docs/architecture/host.md, 3 and 11): an operator's tool, never a step of the
infrastructure code, run under the operator's own credentials.

`add` creates the pool user (no invitation message is sent), optionally puts them in the case-openers group, and
writes their directory item, `sub` → member id, with a conditional put: an existing item is never overwritten, so
no `sub` is ever remapped to another member. The initial password is either typed at a prompt (--prompt) or
generated and shown once on the terminal; it is never written to a file or a log, and a generated one is refused when
the output is not a terminal. It is temporary: the user sets their own at first sign-in.

Run: python tools/provision.py add --profile P --region R --pool-id ID --directory-table T USERNAME MEMBER [--opener]
"""

from __future__ import annotations

import argparse
import getpass
import secrets
import string
import sys
from typing import Any

OPENERS = "case-openers"
#: The pool's policy asks 14 characters of every class; a generated password has 24.
LENGTH = 24
SYMBOLS = "^$*.[]{}()?-!@#%&/,><:;|_~+="


def generated() -> str:
    """A password of every character class the pool's policy asks for, from the system's secure source."""
    classes = (string.ascii_lowercase, string.ascii_uppercase, string.digits, SYMBOLS)
    while True:
        password = "".join(secrets.choice("".join(classes)) for _ in range(LENGTH))
        if all(any(c in cls for c in password) for cls in classes):
            return password


def initial_password(prompt: bool, interactive: bool) -> str:
    if prompt:
        first = getpass.getpass("initial password: ")
        if first != getpass.getpass("again: "):
            raise SystemExit("the passwords differ")
        return first
    if not interactive:
        raise SystemExit("a generated password is shown on a terminal only; use --prompt")
    return generated()


def add(
    cognito: Any,
    dynamodb: Any,
    *,
    pool_id: str,
    directory_table: str,
    username: str,
    member: str,
    password: str,
    opener: bool = False,
) -> str:
    """Create the user, put them in the openers group if asked, and map their `sub` to `member`. Returns the sub."""
    if not member or member == "agent":
        raise SystemExit("a member id is non-empty and is never 'agent'")
    created = cognito.admin_create_user(
        UserPoolId=pool_id, Username=username, TemporaryPassword=password, MessageAction="SUPPRESS"
    )
    attributes = {a["Name"]: a["Value"] for a in created["User"].get("Attributes", [])}
    sub = attributes.get("sub")
    if not sub:
        raise SystemExit("the pool returned no sub for the new user")
    if opener:
        cognito.admin_add_user_to_group(UserPoolId=pool_id, Username=username, GroupName=OPENERS)
    try:
        dynamodb.put_item(
            TableName=directory_table,
            Item={"sub": {"S": sub}, "member": {"S": member}},
            ConditionExpression="attribute_not_exists(#s)",
            ExpressionAttributeNames={"#s": "sub"},
        )
    except Exception as error:
        code = (getattr(error, "response", None) or {}).get("Error", {}).get("Code")
        if code == "ConditionalCheckFailedException":
            raise SystemExit(f"the directory already maps {sub}; it is never remapped") from error
        raise
    return sub


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="provision", description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    adding = commands.add_parser("add", help="create a pool user and their directory item")
    adding.add_argument("username")
    adding.add_argument("member", help="the member id the user acts as in cases")
    adding.add_argument("--opener", action="store_true", help=f"add the user to {OPENERS}")
    adding.add_argument("--prompt", action="store_true", help="type the initial password instead of generating it")
    for name in ("--profile", "--region", "--pool-id", "--directory-table"):
        adding.add_argument(name, required=True)
    args = parser.parse_args(argv)
    password = initial_password(args.prompt, sys.stdout.isatty())
    import boto3

    session = boto3.Session(profile_name=args.profile, region_name=args.region)
    sub = add(
        session.client("cognito-idp"),
        session.client("dynamodb"),
        pool_id=args.pool_id,
        directory_table=args.directory_table,
        username=args.username,
        member=args.member,
        password=password,
        opener=args.opener,
    )
    print(f"created {args.username} (sub {sub}) as member {args.member}{' in ' + OPENERS if args.opener else ''}")
    if not args.prompt:
        print(f"initial password, shown once and stored nowhere: {password}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
