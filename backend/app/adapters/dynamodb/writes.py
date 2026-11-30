"""Items written in batches into a table that has just been made (D522, D523).

A copy of tables and a loaded file both make a table, wait until AWS says it
is active, and write their items 25 a `BatchWriteItem`, sending again what
DynamoDB leaves unprocessed. Either deletes the table again if anything fails.
"""

import asyncio
import time
from collections.abc import Mapping
from typing import Any

from app.adapters.aws_api import Refused
from app.adapters.dynamodb.session import DynamodbSession
from app.adapters.dynamodb.tables import DynamodbTables
from app.adapters.protocol import AdapterError
from app.core.translation import say

# What one BatchWriteItem takes.
BATCH = 25
# How often a batch's unprocessed items are sent again, waiting longer each time.
RETRIES = 8
# How long AWS may take to make a table and its global indexes.
ACTIVE_SECONDS = 600.0
GONE = "ResourceNotFoundException"
IN_USE = "ResourceInUseException"


async def create(session: DynamodbSession, request: Mapping[str, Any]) -> None:
    """ValueError when the name is taken, so a caller says it in its step."""
    try:
        await session.call("create_table", request, passing=(IN_USE,))
    except Refused:
        raise ValueError(say("{name} is already there", name=request["TableName"])) from None


async def active(tables: DynamodbTables, name: str) -> None:
    """A table takes items once it and every global index are active."""
    began = time.monotonic()
    while True:
        table = await tables.described(name)
        if table is not None and table.get("TableStatus") == "ACTIVE" and all(
            index.get("IndexStatus") == "ACTIVE" for index in table.get("GlobalSecondaryIndexes") or []
        ):
            return
        if time.monotonic() - began > ACTIVE_SECONDS:
            raise ValueError(say("AWS has not made the table active in ten minutes"))
        await asyncio.sleep(1.0)


async def drop(session: DynamodbSession, name: str) -> None:
    """Taken out again; a table still being made is waited for first."""
    for _ in range(60):
        try:
            await session.call("delete_table", {"TableName": name}, passing=(IN_USE, GONE))
        except Refused as refused:
            if refused.code == GONE:
                return
            await asyncio.sleep(2.0)
            continue
        except AdapterError:
            return
        return


async def write(session: DynamodbSession, name: str, items: list[dict[str, Any]]) -> None:
    """At most `BATCH` items, put whole; what DynamoDB leaves is sent again."""
    requests: list[Any] = [{"PutRequest": {"Item": item}} for item in items]
    for attempt in range(RETRIES):
        answer = await session.call("batch_write_item", {"RequestItems": {name: requests}})
        requests = list((answer.get("UnprocessedItems") or {}).get(name) or [])
        if not requests:
            return
        await asyncio.sleep(min(0.1 * 2**attempt, 5.0))
    raise ValueError(say("DynamoDB kept refusing some items for want of capacity"))
