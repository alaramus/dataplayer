"""Both ends of a copy of DynamoDB tables into another DynamoDB (D182, D522).

The source describes a table by its `DescribeTable` answer, cut to what a
`CreateTable` request takes: the key, the global and local indexes with their
projections, the capacity mode with its units, the table class. The
destination makes the table from that, waits until AWS says it is active and
writes the items by `BatchWriteItem`, 25 a request. The plan it shows is the
`CreateTable` request as JSON, which is the whole of what is made.

The items travel whole, one item a line in DynamoDB's own JSON, so every type
arrives as itself. A Scan reads them: nothing holds the table still, and the
read is billed. A failure, a refusal or a cancel deletes every table this
copy made.
"""

import asyncio
import json
import re
import time
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any, Literal

from app.adapters.aws_api import Refused
from app.adapters.dynamodb.options import LOCAL_REGION, DynamodbLocal
from app.adapters.dynamodb.reports import in_section
from app.adapters.dynamodb.session import DynamodbSession
from app.adapters.dynamodb.tables import DynamodbTables, TableFacts
from app.adapters.dynamodb.values import canonical, from_typed_json
from app.adapters.protocol import AdapterError, NodeNotFound
from app.adapters.table_copy import (
    MAX_COPIED_TABLES,
    Arrived,
    CopiedTable,
    CopyLoad,
    CopyProblem,
    CopyStatement,
    RowsOf,
    TableCopyPlan,
    TableCopyRequest,
)
from app.core.translation import say

DIALECT = "dynamodb"
_NAME = re.compile(r"[A-Za-z0-9_.-]{3,255}")
# What one BatchWriteItem takes.
BATCH = 25
# How often a batch's unprocessed items are sent again, waiting longer each time.
RETRIES = 8
# How long AWS may take to make a table and its global indexes.
ACTIVE_SECONDS = 600.0
_GONE = "ResourceNotFoundException"
_IN_USE = "ResourceInUseException"


def _key_schema(found: Any) -> list[dict[str, str]]:
    return [
        {"AttributeName": str(part["AttributeName"]), "KeyType": str(part["KeyType"])}
        for part in found or []
    ]


def _projection(found: Mapping[str, Any]) -> dict[str, Any]:
    projection = dict(found.get("Projection") or {})
    shaped: dict[str, Any] = {"ProjectionType": str(projection.get("ProjectionType") or "ALL")}
    if projection.get("NonKeyAttributes"):
        shaped["NonKeyAttributes"] = [str(name) for name in projection["NonKeyAttributes"]]
    return shaped


def _units(found: Mapping[str, Any]) -> dict[str, int]:
    throughput = found.get("ProvisionedThroughput") or {}
    return {
        "ReadCapacityUnits": max(1, int(throughput.get("ReadCapacityUnits") or 1)),
        "WriteCapacityUnits": max(1, int(throughput.get("WriteCapacityUnits") or 1)),
    }


def create_request(facts: TableFacts) -> dict[str, Any]:
    """`CreateTable` as this table would be made again, its name left to the copy."""
    table = facts.description
    provisioned = facts.billing == "PROVISIONED"
    request: dict[str, Any] = {
        "KeySchema": _key_schema(table.get("KeySchema")),
        "AttributeDefinitions": [
            {"AttributeName": str(one["AttributeName"]), "AttributeType": str(one["AttributeType"])}
            for one in table.get("AttributeDefinitions") or []
        ],
        "BillingMode": facts.billing,
    }
    if provisioned:
        request["ProvisionedThroughput"] = _units(table)
    globals_ = [
        {
            "IndexName": str(index["IndexName"]),
            "KeySchema": _key_schema(index.get("KeySchema")),
            "Projection": _projection(index),
            **({"ProvisionedThroughput": _units(index)} if provisioned else {}),
        }
        for index in table.get("GlobalSecondaryIndexes") or []
    ]
    if globals_:
        request["GlobalSecondaryIndexes"] = globals_
    locals_ = [
        {
            "IndexName": str(index["IndexName"]),
            "KeySchema": _key_schema(index.get("KeySchema")),
            "Projection": _projection(index),
        }
        for index in table.get("LocalSecondaryIndexes") or []
    ]
    if locals_:
        request["LocalSecondaryIndexes"] = locals_
    if facts.table_class:
        request["TableClass"] = facts.table_class
    return request


def _left_behind(facts: TableFacts) -> list[str]:
    left: list[str] = []
    if facts.ttl_attribute and facts.ttl_status in ("ENABLED", "ENABLING"):
        left.append(say("time to live on {attribute}", attribute=facts.ttl_attribute))
    if facts.stream:
        left.append(say("the stream"))
    if facts.deletion_protection:
        left.append(say("deletion protection"))
    return left


class DynamodbTableCopy:
    """Both ends of a copy of DynamoDB tables."""

    table_copy_dialect = DIALECT

    def __init__(self, session: DynamodbSession, tables: DynamodbTables) -> None:
        self._session = session
        self._tables = tables

    @property
    def table_copy_database(self) -> str:
        """The region of an account, or DynamoDB Local's address and key:
        without `-sharedDb` it keeps a set of tables per key and region."""
        options = self._session.options
        if isinstance(options, DynamodbLocal):
            return f"{options.endpoint}#{options.access_key_id}/{options.region or LOCAL_REGION}"
        return f"aws:{options.account}/{options.region}"

    # The source's half.

    async def describe_for_copy(self, node_ids: list[str]) -> list[CopiedTable]:
        return [await self._describe(node_id) for node_id in node_ids]

    async def _describe(self, node_id: str) -> CopiedTable:
        if in_section(node_id):
            raise NodeNotFound(node_id)
        facts = await self._tables.facts(node_id, sample=False)
        if facts is None:
            raise NodeNotFound(node_id)
        return CopiedTable(
            node_id=node_id,
            schema_name="",
            name=facts.name,
            row_estimate=facts.item_count,
            left_behind=_left_behind(facts),
            options=json.dumps(create_request(facts), ensure_ascii=False, sort_keys=True),
        )

    @asynccontextmanager
    async def reading_tables(self) -> AsyncIterator[_Items]:
        """Each table scanned when its turn comes: there is no snapshot to hold."""
        yield _Items(self._session)

    # The destination's half.

    async def free_table_names(self, place_node_id: str, wanted: list[str]) -> list[str]:
        taken = set(await self._tables.names())
        free: list[str] = []
        for name in wanted:
            chosen = _free(name, taken)
            taken.add(chosen)
            free.append(chosen)
        return free

    async def plan_table_copy(self, request: TableCopyRequest) -> TableCopyPlan:
        plan = TableCopyPlan()

        def problem(node_id: str | None, message: str, kind: Literal["invalid", "conflict"] = "invalid") -> None:
            plan.problems.append(CopyProblem(node_id=node_id, message=message, kind=kind))

        if request.dialect != DIALECT:
            problem(None, say("These tables are described in another dialect"))
            return plan
        if request.place_node_id != "":
            problem(None, say("Tables are copied into the region itself, not into a table or a report"))
            return plan
        if len(request.tables) > MAX_COPIED_TABLES:
            problem(None, say("Copy at most {count} tables at a time", count=MAX_COPIED_TABLES))
            return plan
        taken = set(await self._tables.names())
        seen: set[str] = set()
        for target in request.tables:
            table = target.table
            name = target.name
            if table.refusal is not None:
                problem(table.node_id, f"{table.name}: {table.refusal}")
                continue
            if not _NAME.fullmatch(name):
                problem(
                    table.node_id,
                    say("A table's name is 3 to 255 letters, digits, _, - and ."),
                )
                continue
            if name in seen:
                problem(table.node_id, say("Two tables cannot both be called {name}", name=name))
                continue
            seen.add(name)
            if name in taken:
                problem(table.node_id, say("{name} is already there", name=name), kind="conflict")
                continue
            plan.statements.append(
                CopyStatement(
                    node_id=table.node_id,
                    title=say("Create table {name}", name=name),
                    sql=json.dumps(_made(target.table, name), indent=2, ensure_ascii=False),
                )
            )
            if request.rows:
                plan.loads.append(CopyLoad(node_id=table.node_id, schema_name="", name=name, columns=[]))
        if plan.loads:
            plan.warnings.append(
                say(
                    "Every item is read by Scan and written by BatchWriteItem: both are billed, "
                    "and a provisioned table may throttle the writes"
                )
            )
        return plan

    async def carry_table_copy(self, request: TableCopyRequest, rows_of: RowsOf, arrived: Arrived) -> None:
        plan = await self.plan_table_copy(request)
        if plan.problems:
            raise ValueError(plan.problems[0].message)
        made: list[str] = []
        step = say("Preparing the copy")
        try:
            for target in request.tables:
                step = say("Create table {name}", name=target.name)
                await self._create(_made(target.table, target.name))
                made.append(target.name)
            for name in made:
                step = say("Waiting for {name} to be active", name=name)
                await self._active(name)
            for load in plan.loads:
                step = say("Rows of {table}", table=load.name)
                await self._load(load, rows_of, arrived)
        except BaseException as failure:
            for name in made:
                await self._drop(name)
            self._tables.forget()
            if isinstance(failure, ValueError | AdapterError):
                said = str(failure) if isinstance(failure, ValueError) else failure.message
                raise ValueError(f"{step}: {said[:1].lower()}{said[1:]}") from None
            raise
        self._tables.forget()

    async def _create(self, request: Mapping[str, Any]) -> None:
        try:
            await self._session.call("create_table", request, passing=(_IN_USE,))
        except Refused:
            raise ValueError(say("{name} is already there", name=request["TableName"])) from None

    async def _active(self, name: str) -> None:
        """A table takes items once it and every global index are active."""
        began = time.monotonic()
        while True:
            table = await self._tables.described(name)
            if table is not None and table.get("TableStatus") == "ACTIVE" and all(
                index.get("IndexStatus") == "ACTIVE" for index in table.get("GlobalSecondaryIndexes") or []
            ):
                return
            if time.monotonic() - began > ACTIVE_SECONDS:
                raise ValueError(say("AWS has not made the table active in ten minutes"))
            await asyncio.sleep(1.0)

    async def _drop(self, name: str) -> None:
        """Taken out again; a table still being made is waited for first."""
        for _ in range(60):
            try:
                await self._session.call("delete_table", {"TableName": name}, passing=(_IN_USE, _GONE))
            except Refused as refused:
                if refused.code == _GONE:
                    return
                await asyncio.sleep(2.0)
                continue
            except AdapterError:
                return
            return

    async def _load(self, load: CopyLoad, rows_of: RowsOf, arrived: Arrived) -> None:
        counted = {"rows": 0, "bytes": 0}
        held = b""
        batch: list[dict[str, Any]] = []
        async for chunk in rows_of(load):
            counted["bytes"] += len(chunk)
            held += chunk
            *lines, held = held.split(b"\n")
            for line in lines:
                if line.strip():
                    batch.append(_item(line))
                    if len(batch) == BATCH:
                        await self._write(load.name, batch)
                        counted["rows"] += len(batch)
                        batch = []
            await arrived(load, counted["rows"], counted["bytes"])
        if held.strip():
            batch.append(_item(held))
        if batch:
            await self._write(load.name, batch)
            counted["rows"] += len(batch)
        await arrived(load, counted["rows"], counted["bytes"])

    async def _write(self, name: str, items: list[dict[str, Any]]) -> None:
        requests: list[Any] = [{"PutRequest": {"Item": item}} for item in items]
        for attempt in range(RETRIES):
            answer = await self._session.call("batch_write_item", {"RequestItems": {name: requests}})
            requests = list((answer.get("UnprocessedItems") or {}).get(name) or [])
            if not requests:
                return
            await asyncio.sleep(min(0.1 * 2**attempt, 5.0))
        raise ValueError(say("DynamoDB kept refusing some items for want of capacity"))


def _made(table: CopiedTable, name: str) -> dict[str, Any]:
    described = json.loads(table.options or "{}")
    if not isinstance(described, dict):
        raise ValueError(say("These tables are described in another dialect"))
    return {"TableName": name, **described}


def _item(line: bytes) -> dict[str, Any]:
    try:
        found = json.loads(line)
        if not isinstance(found, dict):
            raise ValueError(found)
        return {str(name): from_typed_json(value) for name, value in found.items()}
    except ValueError:
        raise ValueError(say("An item did not arrive as DynamoDB JSON")) from None


@dataclass
class _Items:
    session: DynamodbSession

    def rows(self, node_id: str, columns: list[str]) -> AsyncIterator[bytes]:
        return self._read(node_id)

    async def _read(self, node_id: str) -> AsyncIterator[bytes]:
        start: Any = None
        while True:
            params: dict[str, Any] = {"TableName": node_id}
            if start:
                params["ExclusiveStartKey"] = start
            answer = await self.session.call("scan", params)
            lines = [canonical(item).encode() + b"\n" for item in answer.get("Items") or []]
            if lines:
                yield b"".join(lines)
            start = answer.get("LastEvaluatedKey")
            if not start:
                return


def _free(name: str, taken: set[str]) -> str:
    """The name, or the first `…_copy`, `…_copy_2` nothing holds."""
    if name not in taken:
        return name
    number = 1
    while True:
        candidate = f"{name}_copy" if number == 1 else f"{name}_copy_{number}"
        if candidate not in taken:
            return candidate
        number += 1
