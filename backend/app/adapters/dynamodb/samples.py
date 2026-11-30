"""The lab a DynamoDB Local started here is filled with (D518).

Two tables a person can try every read on: `lab_orders`, keyed by customer
and time, with a global index on status that holds every attribute and a
local one on the total, and items of every type; and `lab_events`, keyed by
an id alone, its items expiring by TTL. Made by the adapter's own calls, so
the lab is what any connection would make.
"""

from typing import Any

from app.adapters.dynamodb.session import DynamodbSession
from app.adapters.dynamodb.tables import DynamodbTables
from app.core.translation import say

ORDERS = "lab_orders"
EVENTS = "lab_events"
_CUSTOMERS = ("ada", "brendan", "chiara", "dmitri")
_STATUSES = ("open", "paid", "shipped")


def _order(index: int) -> dict[str, Any]:
    customer = _CUSTOMERS[index % len(_CUSTOMERS)]
    item: dict[str, Any] = {
        "customer": {"S": customer},
        "placed": {"N": str(1_767_225_600 + index * 3600)},
        "status": {"S": _STATUSES[index % len(_STATUSES)]},
        "total": {"N": f"{(index * 7919) % 500 + 1}.{index % 100:02d}"},
        "items": {"L": [{"M": {"sku": {"S": f"sku-{index % 9}"}, "count": {"N": str(index % 4 + 1)}}}]},
        "tags": {"SS": sorted({"lab", _STATUSES[index % 3], customer})},
        "gift": {"BOOL": index % 5 == 0},
    }
    if index % 4 == 0:
        item["note"] = {"S": f"Order {index} left at the door"}
    return item


class DynamodbSamples:
    def __init__(self, session: DynamodbSession, tables: DynamodbTables) -> None:
        self._session = session
        self._tables = tables

    async def install_sample_data(self) -> str:
        existing = set(await self._tables.names())
        if ORDERS not in existing:
            await self._session.call(
                "create_table",
                {
                    "TableName": ORDERS,
                    "KeySchema": [
                        {"AttributeName": "customer", "KeyType": "HASH"},
                        {"AttributeName": "placed", "KeyType": "RANGE"},
                    ],
                    "AttributeDefinitions": [
                        {"AttributeName": "customer", "AttributeType": "S"},
                        {"AttributeName": "placed", "AttributeType": "N"},
                        {"AttributeName": "status", "AttributeType": "S"},
                        {"AttributeName": "total", "AttributeType": "N"},
                    ],
                    "BillingMode": "PAY_PER_REQUEST",
                    "GlobalSecondaryIndexes": [
                        {
                            "IndexName": "by_status",
                            "KeySchema": [
                                {"AttributeName": "status", "KeyType": "HASH"},
                                {"AttributeName": "placed", "KeyType": "RANGE"},
                            ],
                            "Projection": {"ProjectionType": "ALL"},
                        }
                    ],
                    "LocalSecondaryIndexes": [
                        {
                            "IndexName": "by_total",
                            "KeySchema": [
                                {"AttributeName": "customer", "KeyType": "HASH"},
                                {"AttributeName": "total", "KeyType": "RANGE"},
                            ],
                            "Projection": {"ProjectionType": "ALL"},
                        }
                    ],
                },
            )
            for start in range(0, 200, 25):
                await self._session.call(
                    "batch_write_item",
                    {"RequestItems": {ORDERS: [{"PutRequest": {"Item": _order(index)}} for index in range(start, start + 25)]}},
                )
        if EVENTS not in existing:
            await self._session.call(
                "create_table",
                {
                    "TableName": EVENTS,
                    "KeySchema": [{"AttributeName": "id", "KeyType": "HASH"}],
                    "AttributeDefinitions": [{"AttributeName": "id", "AttributeType": "S"}],
                    "BillingMode": "PAY_PER_REQUEST",
                },
            )
            await self._session.call(
                "update_time_to_live",
                {"TableName": EVENTS, "TimeToLiveSpecification": {"Enabled": True, "AttributeName": "expires"}},
            )
            for index in range(20):
                await self._session.call(
                    "put_item",
                    {
                        "TableName": EVENTS,
                        "Item": {
                            "id": {"S": f"evt-{index:03d}"},
                            "kind": {"S": ("login", "logout", "purchase")[index % 3]},
                            "expires": {"N": str(4_102_444_800 + index)},
                            "payload": {"B": f"event {index}".encode()},
                        },
                    },
                )
        self._tables.forget()
        return say("Tables {orders} and {events}, with their items", orders=ORDERS, events=EVENTS)
