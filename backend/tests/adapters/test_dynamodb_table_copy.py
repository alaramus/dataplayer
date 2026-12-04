"""Tables copied into DynamoDB Local (D182, D522).

The test server runs with `-sharedDb`, so both ends are one set of tables
here, told apart by the names the stand gives them.
"""

from collections.abc import AsyncIterator

from app.adapters.dynamodb.adapter import DynamodbAdapter
from app.adapters.table_copy import CopyLoad, TableCopyRequest, TableCopyTarget
from tests.adapters.dynamodb_stand import Stand


async def _carry(
    adapter: DynamodbAdapter, request: TableCopyRequest, broken: bool = False
) -> dict[str, int]:
    arrived: dict[str, int] = {}

    async def note(load: CopyLoad, rows: int, size: int) -> None:
        del size
        arrived[load.name] = rows

    async with adapter.reading_tables() as reading:

        async def rows_of(load: CopyLoad) -> AsyncIterator[bytes]:
            async for chunk in reading.rows(load.node_id, load.columns):
                yield chunk
            if broken:
                yield b'{"id": {"Q": "no such type"}}\n'

        await adapter.carry_table_copy(request, rows_of, note)
    return arrived


def _request(adapter: DynamodbAdapter, targets: list[TableCopyTarget]) -> TableCopyRequest:
    return TableCopyRequest(
        dialect=adapter.table_copy_dialect, place_node_id="", same_database=True, tables=targets
    )


async def test_a_table_arrives_with_its_key_indexes_capacity_and_items(stand: Stand, local: DynamodbAdapter) -> None:
    orders = stand.orders()
    [described] = await local.describe_for_copy([orders])
    assert described.row_estimate == 25 and described.refusal is None
    copy = stand.name("orders_copy")
    stand.made.append(copy)
    request = _request(local, [TableCopyTarget(table=described, name=copy)])
    plan = await local.plan_table_copy(request)
    assert not plan.problems and len(plan.statements) == 1 and plan.warnings
    assert '"by_status"' in plan.statements[0].sql and '"by_total"' in plan.statements[0].sql
    assert await _carry(local, request) == {copy: 25}

    made = stand.client.describe_table(TableName=copy)["Table"]
    original = stand.client.describe_table(TableName=orders)["Table"]
    assert made["KeySchema"] == original["KeySchema"]
    assert [index["IndexName"] for index in made["GlobalSecondaryIndexes"]] == ["by_status"]
    assert [index["IndexName"] for index in made["LocalSecondaryIndexes"]] == ["by_total"]
    assert made["BillingModeSummary"]["BillingMode"] == "PAY_PER_REQUEST"

    def items(name: str) -> list[dict[str, object]]:
        found = stand.client.scan(TableName=name)["Items"]
        return sorted(found, key=lambda item: (item["customer"]["S"], item["placed"]["N"]))

    assert items(copy) == items(orders)


async def test_provisioned_capacity_is_carried(stand: Stand, local: DynamodbAdapter) -> None:
    name = stand.name("provisioned")
    stand.client.create_table(
        TableName=name,
        KeySchema=[{"AttributeName": "id", "KeyType": "HASH"}],
        AttributeDefinitions=[{"AttributeName": "id", "AttributeType": "S"}],
        ProvisionedThroughput={"ReadCapacityUnits": 7, "WriteCapacityUnits": 3},
    )
    stand.made.append(name)
    [described] = await local.describe_for_copy([name])
    copy = stand.name("provisioned_copy")
    stand.made.append(copy)
    await _carry(local, _request(local, [TableCopyTarget(table=described, name=copy)]))
    throughput = stand.client.describe_table(TableName=copy)["Table"]["ProvisionedThroughput"]
    assert (throughput["ReadCapacityUnits"], throughput["WriteCapacityUnits"]) == (7, 3)


async def test_a_taken_name_is_a_conflict_and_a_free_one_is_offered(stand: Stand, local: DynamodbAdapter) -> None:
    orders = stand.orders()
    [described] = await local.describe_for_copy([orders])
    assert await local.free_table_names("", [orders, "fresh_name"]) == [f"{orders}_copy", "fresh_name"]
    # A table's id is its name: the region is no part of it (D536).
    assert await local.copied_node_id("", "fresh_name") == "fresh_name"
    plan = await local.plan_table_copy(_request(local, [TableCopyTarget(table=described, name=orders)]))
    assert [problem.kind for problem in plan.problems] == ["conflict"]
    wrong = await local.plan_table_copy(
        TableCopyRequest(
            dialect="dynamodb",
            place_node_id="\\region",
            same_database=True,
            tables=[TableCopyTarget(table=described, name="x_y_z")],
        )
    )
    assert wrong.problems


async def test_a_failed_copy_takes_its_tables_away(stand: Stand, local: DynamodbAdapter) -> None:
    orders = stand.orders()
    [described] = await local.describe_for_copy([orders])
    copy = stand.name("broken_copy")
    stand.made.append(copy)
    try:
        await _carry(local, _request(local, [TableCopyTarget(table=described, name=copy)]), broken=True)
    except ValueError as failure:
        assert "DynamoDB JSON" in str(failure)
    else:
        raise AssertionError("the copy went through")
    assert copy not in stand.client.list_tables()["TableNames"]


async def test_a_table_is_labelled_by_its_name_alone(stand: Stand, local: DynamodbAdapter) -> None:
    orders = stand.orders()
    [described] = await local.describe_for_copy([orders])
    assert described.label == orders
