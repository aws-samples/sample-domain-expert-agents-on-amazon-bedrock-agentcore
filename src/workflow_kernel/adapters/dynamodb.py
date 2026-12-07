"""The service host's storage (host design §3, §4, §6): a case's journal in DynamoDB, a line too large for an item in
S3, the directory of pool users, and the case's lock.

The case table holds one item per journal line, keyed by the case id and the line's seq. A line is written with a
conditional put (no item at that key yet), so a line is never overwritten and two writers can never both append the
same seq: the second one's put fails and its act stops there, the lines it committed kept. A line larger than an item
allows is written to the bucket under the case's prefix, encrypted with the store's key, and its item holds the
object's key and the line's SHA-256, checked on every read. The journal's own chain (G8) is checked by the audit over
every line, wherever it is held.

The lock is the item at seq 0 of the case: a lease with an owner and an expiry, taken and released with conditional
writes, never deleted. It keeps a second writer from starting an act on a busy case; the conditional puts keep the
journal whole even if a lease runs out.

The directory table maps a pool user's `sub` to a member id. The host only reads it (GetItem); the provisioning tool
writes it, under its own principal.

The clients are passed in (boto3's, or a test's), so nothing here reaches AWS on import.
"""

from __future__ import annotations

import hashlib
import json
import time
import uuid
from collections.abc import Callable, Iterator
from typing import Any

#: An item holds at most 400 KB; a line above this goes to the bucket.
INLINE_LIMIT = 300_000
#: How long a lock is held before another writer may take it, in seconds: longer than any act may run (the host caps
#: an act under 780 s, its ACT_CAP_LIMIT, and the platform cuts a synchronous request at 900 s).
LEASE = 900


class Conflict(Exception):
    """Another writer appended this seq first, or holds the case's lock."""


def _conditional_failed(error: Exception) -> bool:
    response = getattr(error, "response", None) or {}
    return response.get("Error", {}).get("Code") == "ConditionalCheckFailedException"


class DynamoStore:
    """One case's journal: one item per line, appended with a conditional put, read in seq order."""

    def __init__(
        self,
        dynamodb: Any,
        table: str,
        case_id: str,
        *,
        s3: Any = None,
        bucket: str | None = None,
        prefix: str = "cases/",
        kms_key: str | None = None,
    ):
        if not case_id:
            raise ValueError("a store names its case")
        self.dynamodb, self.table, self.case_id = dynamodb, table, case_id
        self.s3, self.bucket, self.prefix, self.kms_key = s3, bucket, prefix, kms_key

    def append(self, line: bytes) -> None:
        if b"\n" in line:
            raise ValueError("a journal line holds no newline")
        seq = int(json.loads(line)["seq"])
        item: dict[str, Any] = {"case": {"S": self.case_id}, "seq": {"N": str(seq)}}
        if len(line) <= INLINE_LIMIT:
            item["line"] = {"B": line}
        else:
            if self.s3 is None or not self.bucket:
                raise ValueError(f"line {seq} of {self.case_id} is {len(line)} bytes, and no bucket holds large lines")
            key = f"{self.prefix}{self.case_id}/{seq}.json"
            extra = {"ServerSideEncryption": "aws:kms", **({"SSEKMSKeyId": self.kms_key} if self.kms_key else {})}
            self.s3.put_object(Bucket=self.bucket, Key=key, Body=line, IfNoneMatch="*", **extra)
            item["object"] = {"S": key}
            item["sha256"] = {"S": hashlib.sha256(line).hexdigest()}
        try:
            self.dynamodb.put_item(
                TableName=self.table,
                Item=item,
                ConditionExpression="attribute_not_exists(#c)",
                ExpressionAttributeNames={"#c": "case"},
            )
        except Exception as error:
            if _conditional_failed(error):
                raise Conflict(f"line {seq} of {self.case_id} was appended by another writer") from error
            raise

    def lines(self) -> Iterator[bytes]:
        out, start = [], None
        while True:
            request: dict[str, Any] = {
                "TableName": self.table,
                "KeyConditionExpression": "#c = :c AND #s > :zero",
                "ExpressionAttributeNames": {"#c": "case", "#s": "seq"},
                "ExpressionAttributeValues": {":c": {"S": self.case_id}, ":zero": {"N": "0"}},
                "ConsistentRead": True,
            }
            if start:
                request["ExclusiveStartKey"] = start
            page = self.dynamodb.query(**request)
            out += [self._line(item) for item in page.get("Items", [])]
            start = page.get("LastEvaluatedKey")
            if not start:
                return iter(out)

    def _line(self, item: dict) -> bytes:
        if "line" in item:
            return bytes(item["line"]["B"])
        key = item["object"]["S"]
        if self.s3 is None or not self.bucket:
            raise ValueError(f"{self.case_id}: a line is held in the bucket, and no bucket is configured")
        line = self.s3.get_object(Bucket=self.bucket, Key=key)["Body"].read()
        if hashlib.sha256(line).hexdigest() != item["sha256"]["S"]:
            raise ValueError(f"{self.case_id}: the line held at {key} is not the one its item records")
        return line


class DynamoLock:
    """A case's lock: the item at seq 0, a lease taken and released with conditional writes."""

    def __init__(self, dynamodb: Any, table: str, *, lease: int = LEASE, clock: Callable[[], float] = time.time):
        self.dynamodb, self.table, self.lease, self.clock = dynamodb, table, lease, clock

    def __call__(self, case_id: str) -> _Held:
        return _Held(self, case_id)

    def _key(self, case_id: str) -> dict:
        return {"case": {"S": case_id}, "seq": {"N": "0"}}

    def take(self, case_id: str, owner: str) -> None:
        now = int(self.clock())
        try:
            self.dynamodb.update_item(
                TableName=self.table,
                Key=self._key(case_id),
                UpdateExpression="SET #o = :me, #e = :until",
                ConditionExpression="attribute_not_exists(#o) OR #e < :now",
                ExpressionAttributeNames={"#o": "owner", "#e": "expires"},
                ExpressionAttributeValues={
                    ":me": {"S": owner},
                    ":until": {"N": str(now + self.lease)},
                    ":now": {"N": str(now)},
                },
            )
        except Exception as error:
            if _conditional_failed(error):
                raise Conflict(f"{case_id} is busy with another act") from error
            raise

    def give_back(self, case_id: str, owner: str) -> None:
        try:
            self.dynamodb.update_item(
                TableName=self.table,
                Key=self._key(case_id),
                UpdateExpression="SET #e = :zero",
                ConditionExpression="#o = :me",
                ExpressionAttributeNames={"#o": "owner", "#e": "expires"},
                ExpressionAttributeValues={":me": {"S": owner}, ":zero": {"N": "0"}},
            )
        except Exception as error:
            if not _conditional_failed(error):  # taken over after its lease ran out: nothing of ours to release
                raise


class _Held:
    def __init__(self, lock: DynamoLock, case_id: str):
        self.lock, self.case_id, self.owner = lock, case_id, uuid.uuid4().hex

    def __enter__(self) -> _Held:
        self.lock.take(self.case_id, self.owner)
        return self

    def __exit__(self, *exc) -> None:
        self.lock.give_back(self.case_id, self.owner)


class DynamoDirectory:
    """The directory of pool users: `sub` → member id, read with a consistent GetItem; never written here."""

    def __init__(self, dynamodb: Any, table: str):
        self.dynamodb, self.table = dynamodb, table

    def member_of(self, sub: str) -> str | None:
        item = self.dynamodb.get_item(
            TableName=self.table,
            Key={"sub": {"S": sub}},
            ConsistentRead=True,
            ProjectionExpression="#m",
            ExpressionAttributeNames={"#m": "member"},
        ).get("Item")
        member = (item or {}).get("member", {}).get("S")
        return member if isinstance(member, str) and member else None
