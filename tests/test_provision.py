"""The provisioning tool (tools/provision.py, host design 3 and 11): a user is created without an invitation, put in
the openers group only when asked, and mapped once; a mapping is never overwritten; a password is never written."""

import string
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from provision import LENGTH, SYMBOLS, add, generated, initial_password  # noqa: E402


class Failed(Exception):
    response = {"Error": {"Code": "ConditionalCheckFailedException"}}


class Cognito:
    def __init__(self):
        self.calls = []

    def admin_create_user(self, **kwargs):
        self.calls.append(("create", kwargs))
        return {"User": {"Attributes": [{"Name": "sub", "Value": f"sub-{kwargs['Username']}"}]}}

    def admin_add_user_to_group(self, **kwargs):
        self.calls.append(("group", kwargs))


class Dynamo:
    def __init__(self):
        self.items = {}

    def put_item(self, TableName, Item, ConditionExpression, ExpressionAttributeNames):
        assert ConditionExpression == "attribute_not_exists(#s)" and ExpressionAttributeNames == {"#s": "sub"}
        key = (TableName, Item["sub"]["S"])
        if key in self.items:
            raise Failed()
        self.items[key] = Item


def test_a_user_is_created_without_an_invitation_and_mapped_once():
    cognito, dynamo = Cognito(), Dynamo()
    sub = add(cognito, dynamo, pool_id="p", directory_table="d", username="ada", member="u1", password="x" * 24)
    assert sub == "sub-ada" and dynamo.items == {("d", "sub-ada"): {"sub": {"S": "sub-ada"}, "member": {"S": "u1"}}}
    ((kind, created),) = cognito.calls  # no group unless asked
    assert kind == "create" and created["MessageAction"] == "SUPPRESS" and created["TemporaryPassword"] == "x" * 24


def test_the_openers_group_only_when_asked():
    cognito = Cognito()
    add(cognito, Dynamo(), pool_id="p", directory_table="d", username="ada", member="u1", password="p", opener=True)
    assert cognito.calls[-1] == ("group", {"UserPoolId": "p", "Username": "ada", "GroupName": "case-openers"})


def test_a_mapping_is_never_overwritten():
    dynamo = Dynamo()
    dynamo.items[("d", "sub-ada")] = {"member": {"S": "u1"}}
    with pytest.raises(SystemExit, match="never remapped"):
        add(Cognito(), dynamo, pool_id="p", directory_table="d", username="ada", member="u2", password="p")
    assert dynamo.items[("d", "sub-ada")] == {"member": {"S": "u1"}}


def test_the_agent_is_no_member():
    with pytest.raises(SystemExit):
        add(Cognito(), Dynamo(), pool_id="p", directory_table="d", username="x", member="agent", password="p")


def test_a_generated_password_has_every_class_and_is_shown_on_a_terminal_only():
    for _ in range(50):
        password = generated()
        assert len(password) == LENGTH
        for cls in (string.ascii_lowercase, string.ascii_uppercase, string.digits, SYMBOLS):
            assert any(c in cls for c in password)
    assert len({generated() for _ in range(20)}) == 20
    with pytest.raises(SystemExit, match="terminal only"):
        initial_password(prompt=False, interactive=False)
