"""Tables, global indexes and TTL made and dropped by actions, each previewed
as the request it sends (D515). Against DynamoDB Local."""

import asyncio
import json

import pytest

from app.adapters.actions import ActionRefused
from app.adapters.dynamodb.adapter import DynamodbAdapter
from tests.adapters.dynamodb_stand import Stand


async def _active(stand: Stand, table: str) -> None:
    for _ in range(40):
        described = stand.client.describe_table(TableName=table)["Table"]
        statuses = [described["TableStatus"], *(one["IndexStatus"] for one in described.get("GlobalSecondaryIndexes", []))]
        if all(status == "ACTIVE" for status in statuses):
            return
        await asyncio.sleep(0.25)
    raise AssertionError(f"{table} never became active")


async def test_a_table_is_previewed_as_its_request_then_made(stand: Stand, local: DynamodbAdapter) -> None:
    name = stand.name("made")
    action = local.action("create_table")
    params = {"name": name, "partition_key": "id", "sort_key": "at", "sort_type": "N", "capacity": "PROVISIONED", "read_units": 3}
    preview = await action.preview(None, params)
    request = json.loads(preview.items[0])
    assert request["KeySchema"] == [{"AttributeName": "id", "KeyType": "HASH"}, {"AttributeName": "at", "KeyType": "RANGE"}]
    assert request["ProvisionedThroughput"] == {"ReadCapacityUnits": 3, "WriteCapacityUnits": 5}
    result = await action.perform(None, params)
    assert result.created_node_id == name
    assert name in stand.client.list_tables()["TableNames"]
    with pytest.raises(ActionRefused, match="already there"):
        await action.perform(None, params)


async def test_a_name_dynamodb_would_refuse_is_refused_first(local: DynamodbAdapter) -> None:
    with pytest.raises(ValueError):
        await local.action("create_table").preview(None, {"name": "a b", "partition_key": "id"})
    with pytest.raises(ValueError):
        await local.action("create_table").preview(None, {"name": "table", "partition_key": "id", "sort_key": "id"})


async def test_a_global_index_is_built_and_dropped(stand: Stand, local: DynamodbAdapter) -> None:
    orders = stand.orders()
    create = local.action("create_global_index")
    params = {"index_name": "by_customer_total", "partition_key": "customer", "sort_key": "total", "sort_type": "N", "projection": "KEYS_ONLY"}
    preview = await create.preview(orders, params)
    assert json.loads(preview.items[0])["GlobalSecondaryIndexUpdates"][0]["Create"]["IndexName"] == "by_customer_total"
    result = await create.perform(orders, params)
    assert "being built" in result.message
    with pytest.raises(ActionRefused, match="already a key of type"):
        await create.preview(orders, params | {"index_name": "other", "partition_key": "status", "partition_type": "N"})
    await _active(stand, orders)
    model = await local.relation_model(orders)
    assert "by_customer_total" in {index.name for index in model.indexes}
    drop = local.action("drop_global_index")
    with pytest.raises(ActionRefused, match="no global index"):
        await drop.preview(orders, {"index_name": "by_total"})
    await drop.perform(orders, {"index_name": "by_customer_total"})


async def test_ttl_is_turned_on_and_off(stand: Stand, local: DynamodbAdapter) -> None:
    table = stand.plain()
    ttl = local.action("set_time_to_live")
    with pytest.raises(ActionRefused, match="TTL is off"):
        await ttl.preview(table, {})
    await ttl.perform(table, {"attribute": "expires"})
    assert stand.client.describe_time_to_live(TableName=table)["TimeToLiveDescription"]["TimeToLiveStatus"] == "ENABLED"
    preview = await ttl.preview(table, {})
    assert json.loads(preview.items[0])["TimeToLiveSpecification"] == {"Enabled": False, "AttributeName": "expires"}


async def test_a_table_is_dropped_only_with_its_name_typed(stand: Stand, local: DynamodbAdapter) -> None:
    table = stand.plain()
    drop = local.action("drop_relation")
    blocked = await drop.preview(table, {})
    assert blocked.blocked
    with pytest.raises(ActionRefused):
        await drop.perform(table, {"confirm_name": "wrong"})
    assert not (await drop.preview(table, {"confirm_name": table})).blocked
    await drop.perform(table, {"confirm_name": table})
    assert table not in stand.client.list_tables()["TableNames"]


async def test_actions_are_offered_where_they_apply(stand: Stand, local: DynamodbAdapter) -> None:
    table = stand.plain()
    assert [one.name for one in await local.available(None)] == ["create_table", "load_csv"]
    assert {one.name for one in await local.available(table)} == {
        "create_global_index",
        "drop_global_index",
        "set_time_to_live",
        "describe_model",
        "drop_relation",
    }
    assert await local.available("\\region/tables") == []
