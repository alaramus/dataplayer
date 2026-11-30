"""Tables found by name, every item of a read exported (D517), each table
measured, and the lab a DynamoDB Local started here gets (D518)."""

from app.adapters.dynamodb.adapter import DynamodbAdapter
from app.adapters.dynamodb.samples import EVENTS, ORDERS
from app.adapters.export import ExportRequest
from app.adapters.fetch import FetchRequest
from app.adapters.search import NodeSearchRequest, SearchBounds
from tests.adapters.dynamodb_stand import Stand


async def test_tables_and_reports_are_found_by_name(stand: Stand, local: DynamodbAdapter) -> None:
    orders = stand.orders()
    found = await local.search_nodes(NodeSearchRequest(query=orders, limit=10))
    assert [match.node.id for match in found.matches] == [orders]
    reports = await local.search_nodes(NodeSearchRequest(query="capacity", node_id="\\region", limit=10))
    assert [match.node.id for match in reports.matches] == ["\\region/capacity"]
    batches = [batch async for batch in local.enumerate_names(10_000, SearchBounds.within(5))]
    assert orders in {name.node.name for batch in batches for name in batch.names}


async def test_an_export_walks_every_item_of_a_read(stand: Stand, local: DynamodbAdapter) -> None:
    orders = stand.orders()
    every = [batch async for batch in local.export_rows(ExportRequest(node_id=orders, columns=["placed", "nothing"]))]
    rows = [row for batch in every for row in batch.rows]
    assert sorted(int(row[0] or 0) for row in rows) == list(range(25))
    assert {row[1] for row in rows} == {None}
    queried = [
        row
        async for batch in local.export_rows(
            ExportRequest(
                node_id=orders,
                columns=["placed"],
                filters=[{"column": "customer", "op": "eq", "value": "c2"}],
                sort=[{"column": "placed", "descending": True}],
            )
        )
        for row in batch.rows
    ]
    assert queried[0] == ["23"] and len(queried) == 8


async def test_each_table_is_measured_from_its_description(stand: Stand, local: DynamodbAdapter) -> None:
    orders = stand.orders()
    samples = await local.metric_samples()
    by_table = {(sample.field, sample.label): sample.value for sample in samples if sample.metric == "table"}
    assert by_table[("items", orders)] == 25
    assert by_table[("size", orders)] > 0
    assert [preset.key for preset in local.metric_presets()] == ["dynamodb-tables"]


async def test_the_lab_is_two_tables_with_items(stand: Stand, local: DynamodbAdapter) -> None:
    for name in (ORDERS, EVENTS):
        if name in stand.client.list_tables()["TableNames"]:
            stand.client.delete_table(TableName=name)
    try:
        said = await local.install_sample_data()
        assert ORDERS in said
        assert stand.client.scan(TableName=ORDERS, Select="COUNT")["Count"] == 200
        assert stand.client.describe_time_to_live(TableName=EVENTS)["TimeToLiveDescription"]["AttributeName"] == "expires"
        page = await local.fetch(
            FetchRequest(node_id=ORDERS, filters=[{"column": "status", "op": "eq", "value": "paid"}])
        )
        assert page.cost is not None and "by_status" in (page.cost.note or "")
    finally:
        for name in (ORDERS, EVENTS):
            stand.client.delete_table(TableName=name)
