"""DynamoDB Local as a person would fill it, for the DynamoDB tests (D511).

Each test gets tables of its own names, so tests never see each other's items
on the shared server; the tables are deleted after it.
"""

import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import boto3
import pytest

from app.adapters.dynamodb.adapter import DynamodbAdapter
from app.adapters.dynamodb.options import DynamodbLocal
from app.adapters.registry import AdapterContext
from tests.utils.services import DYNAMODB


def endpoint() -> str:
    return DYNAMODB.require().replace("dynamodb://", "http://", 1)


def client(url: str) -> Any:
    return boto3.client(
        "dynamodb", endpoint_url=url, region_name="us-east-1", aws_access_key_id="local", aws_secret_access_key="local"
    )


def adapter(url: str) -> DynamodbAdapter:
    options = DynamodbLocal(endpoint=url)
    return DynamodbAdapter(options, AdapterContext(home_dir=Path(".")))


class Stand:
    def __init__(self, url: str) -> None:
        self.url = url
        self.client = client(url)
        self.prefix = f"t{uuid.uuid4().hex[:10]}"
        self.made: list[str] = []

    def name(self, base: str) -> str:
        return f"{self.prefix}_{base}"

    def orders(self) -> str:
        """`customer` + `placed`, a global index on `status`, a local one on
        `total`, 25 items of several types."""
        name = self.name("orders")
        self.client.create_table(
            TableName=name,
            KeySchema=[
                {"AttributeName": "customer", "KeyType": "HASH"},
                {"AttributeName": "placed", "KeyType": "RANGE"},
            ],
            AttributeDefinitions=[
                {"AttributeName": "customer", "AttributeType": "S"},
                {"AttributeName": "placed", "AttributeType": "N"},
                {"AttributeName": "status", "AttributeType": "S"},
                {"AttributeName": "total", "AttributeType": "N"},
            ],
            BillingMode="PAY_PER_REQUEST",
            GlobalSecondaryIndexes=[
                {
                    "IndexName": "by_status",
                    "KeySchema": [
                        {"AttributeName": "status", "KeyType": "HASH"},
                        {"AttributeName": "placed", "KeyType": "RANGE"},
                    ],
                    "Projection": {"ProjectionType": "ALL"},
                }
            ],
            LocalSecondaryIndexes=[
                {
                    "IndexName": "by_total",
                    "KeySchema": [
                        {"AttributeName": "customer", "KeyType": "HASH"},
                        {"AttributeName": "total", "KeyType": "RANGE"},
                    ],
                    "Projection": {"ProjectionType": "ALL"},
                }
            ],
        )
        self.made.append(name)
        for index in range(25):
            self.client.put_item(
                TableName=name,
                Item={
                    "customer": {"S": f"c{index % 3}"},
                    "placed": {"N": str(index)},
                    "status": {"S": "open" if index % 2 else "done"},
                    "total": {"N": f"{index}.5"},
                    "tags": {"SS": ["red", f"t{index}"]},
                    "meta": {"M": {"paid": {"BOOL": index % 2 == 0}, "note": {"S": "x"}}},
                },
            )
        return name

    def plain(self, base: str = "plain") -> str:
        """A table keyed by a string alone, empty."""
        name = self.name(base)
        self.client.create_table(
            TableName=name,
            KeySchema=[{"AttributeName": "id", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "id", "AttributeType": "S"}],
            BillingMode="PAY_PER_REQUEST",
        )
        self.made.append(name)
        return name

    def drop(self) -> None:
        for name in self.client.list_tables()["TableNames"]:
            if name.startswith(self.prefix):
                self.client.delete_table(TableName=name)


@pytest.fixture
def stand() -> Iterator[Stand]:
    made = Stand(endpoint())
    try:
        yield made
    finally:
        made.drop()


@pytest.fixture
def local(stand: Stand) -> DynamodbAdapter:
    return adapter(stand.url)
