"""The host's storage (adapters/dynamodb.py, host design §3, §4): conditional appends, large lines in the bucket, the
case lock and the read-only directory, against in-memory stand-ins for the two clients (no AWS)."""

import json
import threading

import pytest

from workflow_kernel.adapters.clock import UtcClock
from workflow_kernel.adapters.dynamodb import INLINE_LIMIT, Conflict, DynamoDirectory, DynamoLock, DynamoStore
from workflow_kernel.kernel.audit import audit
from workflow_kernel.kernel.engine import Engine
from workflow_kernel.kernel.journal import TIME


class Failed(Exception):
    def __init__(self, code="ConditionalCheckFailedException"):
        super().__init__(code)
        self.response = {"Error": {"Code": code}}


class Dynamo:
    """A table per name, with the expressions the adapter sends and nothing more; a query pages every `page` items."""

    def __init__(self, page=2):
        self.tables: dict[str, dict] = {}
        self.page, self.calls = page, []
        self.guard = threading.Lock()

    def _key(self, item):
        return tuple(sorted((k, json.dumps(v, default=str)) for k, v in item.items() if k in ("case", "seq", "sub")))

    def put_item(self, TableName, Item, ConditionExpression, ExpressionAttributeNames):
        self.calls.append(("put_item", TableName))
        assert ConditionExpression == "attribute_not_exists(#c)" and ExpressionAttributeNames == {"#c": "case"}
        with self.guard:
            table = self.tables.setdefault(TableName, {})
            if self._key(Item) in table:
                raise Failed()
            table[self._key(Item)] = dict(Item)

    def query(self, TableName, KeyConditionExpression, ExpressionAttributeNames, ExpressionAttributeValues, **rest):
        self.calls.append(("query", TableName, rest.get("ConsistentRead")))
        case = ExpressionAttributeValues[":c"]["S"]
        items = sorted(
            (i for i in self.tables.get(TableName, {}).values() if i["case"]["S"] == case and int(i["seq"]["N"]) > 0),
            key=lambda i: int(i["seq"]["N"]),
        )
        start = int(rest["ExclusiveStartKey"]["seq"]["N"]) if "ExclusiveStartKey" in rest else 0
        items = [i for i in items if int(i["seq"]["N"]) > start]
        page = items[: self.page]
        out = {"Items": page}
        if len(items) > self.page:
            out["LastEvaluatedKey"] = {"case": page[-1]["case"], "seq": page[-1]["seq"]}
        return out

    def update_item(
        self, TableName, Key, UpdateExpression, ConditionExpression, ExpressionAttributeNames, ExpressionAttributeValues
    ):
        self.calls.append(("update_item", TableName))
        values = ExpressionAttributeValues
        with self.guard:
            table = self.tables.setdefault(TableName, {})
            item = table.get(self._key(Key))
            if ConditionExpression == "attribute_not_exists(#o) OR #e < :now":
                if item is not None and "owner" in item and int(item["expires"]["N"]) >= int(values[":now"]["N"]):
                    raise Failed()
                table[self._key(Key)] = {**Key, "owner": values[":me"], "expires": values[":until"]}
            elif ConditionExpression == "#o = :me":
                if item is None or item.get("owner") != values[":me"]:
                    raise Failed()
                item["expires"] = values[":zero"]
            else:
                raise AssertionError(ConditionExpression)

    def get_item(self, TableName, Key, ConsistentRead, ProjectionExpression, ExpressionAttributeNames):
        self.calls.append(("get_item", TableName, ConsistentRead))
        item = self.tables.get(TableName, {}).get(self._key(Key))
        return {"Item": {"member": item["member"]}} if item else {}


class Body:
    def __init__(self, data):
        self.data = data

    def read(self):
        return self.data


class S3:
    def __init__(self):
        self.objects, self.puts = {}, []

    def put_object(self, Bucket, Key, Body, IfNoneMatch, **extra):
        self.puts.append((Bucket, Key, extra))
        assert IfNoneMatch == "*"
        if (Bucket, Key) in self.objects:
            raise Failed("PreconditionFailed")
        self.objects[(Bucket, Key)] = Body

    def get_object(self, Bucket, Key):
        return {"Body": Body(self.objects[(Bucket, Key)])}


def store(dynamo, case="case-1", s3=None):
    return DynamoStore(dynamo, "cases", case, s3=s3, bucket="b" if s3 else None, kms_key="key-1" if s3 else None)


def test_a_case_is_appended_and_read_back_in_order_across_pages_and_passes_its_audit():
    dynamo = Dynamo(page=2)
    engine = Engine(store(dynamo), UtcClock())
    assert engine.open_case("u1").ok and engine.post("u1", "one").ok and engine.post("u1", "two").ok
    lines = list(store(dynamo).lines())
    assert [json.loads(line)["seq"] for line in lines] == [1, 2, 3] and audit(lines).findings == ()
    assert all(call[2] is True for call in dynamo.calls if call[0] == "query")  # consistent reads only
    assert list(store(dynamo, "case-2").lines()) == []  # cases are apart


def test_a_seq_is_never_written_twice():
    dynamo = Dynamo()
    first, second = Engine(store(dynamo), UtcClock()), Engine(store(dynamo), UtcClock())
    assert first.open_case("u1").ok
    with pytest.raises(Conflict):
        second.open_case("u2")  # the second writer's line 1 exists already
    assert [json.loads(line)["data"] for line in store(dynamo).lines()] == [{"admin": "u1"}]


def test_a_line_too_large_for_an_item_is_held_in_the_bucket_encrypted_and_checked_on_read():
    dynamo, s3 = Dynamo(), S3()
    engine = Engine(store(dynamo, s3=s3), UtcClock())
    engine.open_case("u1")
    engine.bind("u1", "u1", "user")
    big = "x" * (INLINE_LIMIT + 10)
    assert engine.add_document("u1", "big", big).ok
    ((bucket, key, extra),) = s3.puts
    assert (bucket, key) == ("b", "cases/case-1/3.json")
    assert extra == {"ServerSideEncryption": "aws:kms", "SSEKMSKeyId": "key-1"}
    lines = list(store(dynamo, s3=s3).lines())
    assert json.loads(lines[-1])["data"]["text"] == big and audit(lines).findings == ()
    s3.objects[("b", key)] = s3.objects[("b", key)].replace(b"xxxx", b"yyyy", 1)
    with pytest.raises(ValueError, match="not the one its item records"):
        list(store(dynamo, s3=s3).lines())
    with pytest.raises(ValueError, match="no bucket"):
        Engine(store(Dynamo()), UtcClock()).journal.append("document.added", "2026-01-01T00:00:00Z", {"t": big})


def test_the_lock_admits_one_writer_until_its_lease_runs_out():
    dynamo, now = Dynamo(), [1000.0]
    lock = DynamoLock(dynamo, "cases", lease=60, clock=lambda: now[0])
    with lock("case-1"):
        with pytest.raises(Conflict, match="busy"), lock("case-1"):
            pass
    with lock("case-1"):  # released: taken again
        now[0] += 61  # the lease runs out while held
        with lock("case-1"):  # another writer takes it; the first one's release then finds nothing of its own
            pass
    assert list(store(dynamo).lines()) == []  # the lock item is no journal line
    assert not any(call[0] == "delete_item" for call in dynamo.calls)


def test_the_directory_maps_a_sub_to_its_member_and_nothing_else():
    dynamo = Dynamo()
    dynamo.tables["directory"] = {
        (("sub", json.dumps({"S": "sub-1"})),): {"sub": {"S": "sub-1"}, "member": {"S": "u1"}}
    }
    directory = DynamoDirectory(dynamo, "directory")
    assert directory.member_of("sub-1") == "u1" and directory.member_of("sub-2") is None
    assert {call[0] for call in dynamo.calls} == {"get_item"} and all(call[2] for call in dynamo.calls)


def test_the_clock_is_utc_iso_8601():
    stamp = UtcClock().now()
    assert len(stamp) == 20 and stamp.endswith("Z") and stamp[10] == "T" and TIME.match(stamp)  # the journal's `at`
