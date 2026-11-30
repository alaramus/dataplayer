"""What DynamoDB says of a table, and the attributes a sample of its items has (D511, D512).

`DescribeTable` gives the key, the secondary indexes, the capacity and the
item count and size, which AWS refreshes about every six hours; TTL is asked
of `DescribeTimeToLive`. A table states no attributes beyond its keys, so the
rest are read from the first items a Scan answers, as MongoDB's fields are
read from a sample (D284). Kept briefly per table: a page, its filters and an
edit each need them, and a sample costs read capacity.
"""

import time
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Any, Literal

from app.adapters.aws_api import Refused
from app.adapters.dynamodb.session import DynamodbSession
from app.adapters.dynamodb.values import Tag, tag_of

# Items a sample reads for the attributes beyond the key.
SAMPLE_ITEMS = 100
# How long a table's facts are believed.
KEPT_SECONDS = 30.0
# Tables a listing reads at most.
TABLES_AT_MOST = 2000

Billing = Literal["PAY_PER_REQUEST", "PROVISIONED"]


@dataclass(frozen=True)
class KeyPart:
    name: str
    tag: Tag


@dataclass(frozen=True)
class SecondaryIndex:
    name: str
    kind: Literal["global", "local"]
    partition: KeyPart
    sort: KeyPart | None
    projection: str
    projected: tuple[str, ...]
    status: str | None
    item_count: int | None
    size_bytes: int | None
    read_units: int | None
    write_units: int | None

    @property
    def keys(self) -> tuple[KeyPart, ...]:
        return (self.partition,) if self.sort is None else (self.partition, self.sort)


@dataclass(frozen=True)
class Sampled:
    name: str
    # None for an attribute only ever NULL in the sample.
    tag: Tag | None
    everywhere: bool


@dataclass(frozen=True)
class TableFacts:
    name: str
    status: str
    partition: KeyPart
    sort: KeyPart | None
    indexes: tuple[SecondaryIndex, ...]
    billing: Billing
    read_units: int | None
    write_units: int | None
    item_count: int | None
    size_bytes: int | None
    created_at: datetime | None
    ttl_attribute: str | None
    ttl_status: str | None
    deletion_protection: bool
    table_class: str | None
    stream: str | None
    description: Mapping[str, Any]
    fields: tuple[Sampled, ...] = field(default=())

    @property
    def keys(self) -> tuple[KeyPart, ...]:
        return (self.partition,) if self.sort is None else (self.partition, self.sort)

    @property
    def key_names(self) -> tuple[str, ...]:
        return tuple(part.name for part in self.keys)

    def index(self, name: str) -> SecondaryIndex | None:
        return next((one for one in self.indexes if one.name == name), None)


def _int(value: Any) -> int | None:
    return int(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def _keys(schema: Iterable[Mapping[str, Any]], types: Mapping[str, Tag]) -> tuple[KeyPart, KeyPart | None]:
    partition: KeyPart | None = None
    sort: KeyPart | None = None
    for part in schema:
        name = str(part.get("AttributeName"))
        made = KeyPart(name=name, tag=types.get(name, "S"))
        if part.get("KeyType") == "HASH":
            partition = made
        else:
            sort = made
    if partition is None:
        raise ValueError("a key schema without a partition key")
    return partition, sort


def _index(found: Mapping[str, Any], kind: Literal["global", "local"], types: Mapping[str, Tag]) -> SecondaryIndex:
    partition, sort = _keys(found.get("KeySchema") or [], types)
    projection = found.get("Projection") or {}
    throughput = found.get("ProvisionedThroughput") or {}
    return SecondaryIndex(
        name=str(found.get("IndexName")),
        kind=kind,
        partition=partition,
        sort=sort,
        projection=str(projection.get("ProjectionType") or "ALL"),
        projected=tuple(str(one) for one in projection.get("NonKeyAttributes") or []),
        status=str(found["IndexStatus"]) if "IndexStatus" in found else None,
        item_count=_int(found.get("ItemCount")),
        size_bytes=_int(found.get("IndexSizeBytes")),
        read_units=_int(throughput.get("ReadCapacityUnits")) or None,
        write_units=_int(throughput.get("WriteCapacityUnits")) or None,
    )


def facts_of(table: Mapping[str, Any], ttl: Mapping[str, Any] | None) -> TableFacts:
    """A table as `DescribeTable` and `DescribeTimeToLive` answered it."""
    types: dict[str, Tag] = {}
    for one in table.get("AttributeDefinitions") or []:
        tag = str(one.get("AttributeType"))
        types[str(one.get("AttributeName"))] = "N" if tag == "N" else "B" if tag == "B" else "S"
    partition, sort = _keys(table.get("KeySchema") or [], types)
    billing: Billing = (
        "PAY_PER_REQUEST"
        if (table.get("BillingModeSummary") or {}).get("BillingMode") == "PAY_PER_REQUEST"
        else "PROVISIONED"
    )
    throughput = table.get("ProvisionedThroughput") or {}
    provisioned = billing == "PROVISIONED"
    created = table.get("CreationDateTime")
    stream = table.get("StreamSpecification") or {}
    ttl = ttl or {}
    return TableFacts(
        name=str(table.get("TableName")),
        status=str(table.get("TableStatus") or ""),
        partition=partition,
        sort=sort,
        indexes=(
            *(_index(one, "global", types) for one in table.get("GlobalSecondaryIndexes") or []),
            *(_index(one, "local", types) for one in table.get("LocalSecondaryIndexes") or []),
        ),
        billing=billing,
        read_units=_int(throughput.get("ReadCapacityUnits")) if provisioned else None,
        write_units=_int(throughput.get("WriteCapacityUnits")) if provisioned else None,
        item_count=_int(table.get("ItemCount")),
        size_bytes=_int(table.get("TableSizeBytes")),
        created_at=created if isinstance(created, datetime) else None,
        ttl_attribute=str(ttl["AttributeName"]) if ttl.get("AttributeName") else None,
        ttl_status=str(ttl["TimeToLiveStatus"]) if ttl.get("TimeToLiveStatus") else None,
        deletion_protection=bool(table.get("DeletionProtectionEnabled")),
        table_class=str((table.get("TableClassSummary") or {}).get("TableClass") or "") or None,
        stream=str(stream.get("StreamViewType") or "") or None if stream.get("StreamEnabled") else None,
        description=dict(table),
    )


def sampled_fields(facts: TableFacts, items: Sequence[Mapping[str, Mapping[str, Any]]]) -> tuple[Sampled, ...]:
    """The key first, then the index keys, then every attribute met, in the
    order first met; a type is the one every item agrees on, else mixed."""
    order: list[str] = list(facts.key_names)
    known: dict[str, Tag | None] = {part.name: part.tag for part in facts.keys}
    for index in facts.indexes:
        for part in index.keys:
            if part.name not in known:
                order.append(part.name)
                known[part.name] = part.tag
    seen: dict[str, Tag | None] = {}
    counts: dict[str, int] = {}
    for item in items:
        for name, value in item.items():
            tag = tag_of(value)
            counts[name] = counts.get(name, 0) + 1
            if name not in seen:
                seen[name] = None if tag == "NULL" else tag
                if name not in known:
                    order.append(name)
            elif tag != "NULL" and seen[name] != tag:
                seen[name] = tag if seen[name] is None else "mixed"
    result: list[Sampled] = []
    for name in order:
        keyed = name in facts.key_names
        tag = known[name] if name in known else seen.get(name)
        result.append(Sampled(name=name, tag=tag, everywhere=keyed or (bool(items) and counts.get(name, 0) == len(items))))
    return tuple(result)


class DynamodbTables:
    """Tables described and sampled, each kept for a few seconds."""

    def __init__(self, session: DynamodbSession) -> None:
        self._session = session
        self._kept: dict[tuple[str, bool], tuple[float, TableFacts]] = {}

    def forget(self, name: str | None = None) -> None:
        if name is None:
            self._kept.clear()
            return
        for key in [key for key in self._kept if key[0] == name]:
            del self._kept[key]

    async def names(self) -> list[str]:
        names: list[str] = []
        start = ""
        while len(names) < TABLES_AT_MOST:
            params: dict[str, Any] = {"Limit": 100} | ({"ExclusiveStartTableName": start} if start else {})
            answer = await self._session.call("list_tables", params)
            names += [str(one) for one in answer.get("TableNames") or []]
            start = str(answer.get("LastEvaluatedTableName") or "")
            if not start:
                break
        return names[:TABLES_AT_MOST]

    async def described(self, name: str) -> dict[str, Any] | None:
        try:
            answer = await self._session.call(
                "describe_table", {"TableName": name}, passing=("ResourceNotFoundException",)
            )
        except Refused:
            return None
        return dict(answer.get("Table") or {})

    async def facts(self, name: str, *, sample: bool = True) -> TableFacts | None:
        kept = self._kept.get((name, sample)) or (self._kept.get((name, True)) if not sample else None)
        if kept is not None and time.monotonic() - kept[0] < KEPT_SECONDS:
            return kept[1]
        table = await self.described(name)
        if table is None:
            return None
        try:
            ttl = (
                await self._session.call(
                    "describe_time_to_live", {"TableName": name}, passing=("ResourceNotFoundException",)
                )
            ).get("TimeToLiveDescription")
        except Refused:
            return None
        facts = facts_of(table, ttl)
        if sample:
            answer = await self._session.call("scan", {"TableName": name, "Limit": SAMPLE_ITEMS})
            items = [one for one in answer.get("Items") or [] if isinstance(one, dict)]
            facts = replace(facts, fields=sampled_fields(facts, items))
        self._kept[(name, sample)] = (time.monotonic(), facts)
        return facts
