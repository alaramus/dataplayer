"""A delimited file loaded as a table, and tables written as code (D523).
Against DynamoDB Local."""

import io

import pytest

from app.adapters.actions import ActionRefused
from app.adapters.dynamodb.adapter import DynamodbAdapter
from tests.adapters.dynamodb_stand import Stand


class _Upload:
    def __init__(self, data: bytes, filename: str) -> None:
        self._body = io.BytesIO(data)
        self.filename = filename
        self.content_type = "text/csv"

    async def read(self, size: int) -> bytes:
        return self._body.read(size)


async def test_a_file_becomes_a_table_keyed_by_its_first_column(stand: Stand, local: DynamodbAdapter) -> None:
    name = stand.name("cities")
    stand.made.append(name)
    rows = "".join(f"c{index},{index * 10}\n" for index in range(60))
    answer = await local.action("load_csv").perform_with_file(
        "", {"name": name}, _Upload(f"city,people\n{rows}Oslo,\n".encode(), "cities.csv")
    )
    assert answer.made_node_ids == [name] and "61" in answer.message and answer.reload_node_ids == [None]
    table = stand.client.describe_table(TableName=name)["Table"]
    assert table["KeySchema"] == [{"AttributeName": "city", "KeyType": "HASH"}]
    assert table["BillingModeSummary"]["BillingMode"] == "PAY_PER_REQUEST"
    oslo = stand.client.get_item(TableName=name, Key={"city": {"S": "Oslo"}})["Item"]
    assert oslo == {"city": {"S": "Oslo"}}
    assert stand.client.get_item(TableName=name, Key={"city": {"S": "c3"}})["Item"]["people"] == {"S": "30"}
    assert stand.client.scan(TableName=name, Select="COUNT")["Count"] == 61


async def test_a_key_missing_or_twice_is_refused_before_a_table_is_made(stand: Stand, local: DynamodbAdapter) -> None:
    name = stand.name("twice")
    with pytest.raises(ActionRefused, match="two lines"):
        await local.action("load_csv").perform_with_file(
            None, {"name": name}, _Upload(b"id,v\na,1\na,2\n", "twice.csv")
        )
    with pytest.raises(ActionRefused, match="partition key"):
        await local.action("load_csv").perform_with_file(
            None, {"name": name}, _Upload(b"id,v\n,1\n", "blank.csv")
        )
    assert name not in stand.client.list_tables()["TableNames"]


async def test_a_taken_name_and_a_schema_are_refused(stand: Stand, local: DynamodbAdapter) -> None:
    table = stand.plain()
    with pytest.raises(ActionRefused):
        await local.action("load_csv").perform_with_file(None, {"name": table}, _Upload(b"id\na\n", "x.csv"))
    with pytest.raises(ActionRefused):
        await local.action("load_csv").perform_with_file(
            None, {"name": stand.name("fresh"), "schema_name": "elsewhere"}, _Upload(b"id\na\n", "x.csv")
        )


async def test_tables_are_written_as_code(stand: Stand, local: DynamodbAdapter) -> None:
    orders = stand.orders()
    download = await local.action("describe_model").download([orders], {"dialect": "dbml"})
    body = b"".join([chunk async for chunk in download.body]).decode()
    assert download.metadata.filename == f"{orders}.dbml"
    assert "customer" in body and "placed" in body and "status" in body
    python = await local.action("describe_model").download([orders], {"dialect": "sqlalchemy"})
    assert b"customer" in b"".join([chunk async for chunk in python.body])
    with pytest.raises(ActionRefused):
        await local.action("describe_model").download(["\\region/tables"], {"dialect": "dbml"})
