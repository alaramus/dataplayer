"""A DynamoDB table's items as rows: Query by the key, Scan otherwise, pages by
LastEvaluatedKey (D511–D513). Against DynamoDB Local."""

from typing import Any

import pytest

from app.adapters.content import ContentRequest, JsonContent
from app.adapters.dynamodb.adapter import DynamodbAdapter
from app.adapters.dynamodb.fetch import DEPTH_CEILING, plan
from app.adapters.dynamodb.tables import facts_of, sampled_fields
from app.adapters.fetch import FetchRequest, ScalarFilter, Sort
from app.adapters.protocol import NodeNotFound
from tests.adapters.dynamodb_stand import Stand, adapter

_TABLE = {
    "TableName": "orders",
    "KeySchema": [
        {"AttributeName": "customer", "KeyType": "HASH"},
        {"AttributeName": "placed", "KeyType": "RANGE"},
    ],
    "AttributeDefinitions": [
        {"AttributeName": "customer", "AttributeType": "S"},
        {"AttributeName": "placed", "AttributeType": "N"},
        {"AttributeName": "status", "AttributeType": "S"},
    ],
    "GlobalSecondaryIndexes": [
        {
            "IndexName": "by_status",
            "KeySchema": [{"AttributeName": "status", "KeyType": "HASH"}],
            "Projection": {"ProjectionType": "ALL"},
            "IndexStatus": "ACTIVE",
        },
        {
            "IndexName": "keys_only",
            "KeySchema": [{"AttributeName": "region", "KeyType": "HASH"}],
            "Projection": {"ProjectionType": "KEYS_ONLY"},
            "IndexStatus": "ACTIVE",
        },
    ],
    "BillingModeSummary": {"BillingMode": "PAY_PER_REQUEST"},
}


def _facts() -> Any:
    facts = facts_of(_TABLE, {"TimeToLiveStatus": "ENABLED", "AttributeName": "expires"})
    items = [{"customer": {"S": "a"}, "placed": {"N": "1"}, "status": {"S": "x"}, "region": {"S": "eu"}, "total": {"N": "2"}}]
    from dataclasses import replace

    return replace(facts, fields=sampled_fields(facts, items))


def _request(node_id: str, **changes: Any) -> FetchRequest:
    return FetchRequest.model_validate({"node_id": node_id} | changes)


def test_a_filter_on_the_partition_key_reads_by_query() -> None:
    made = plan(
        _facts(),
        filters=[
            ScalarFilter(column="customer", op="eq", value="a"),
            ScalarFilter(column="placed", op="gt", value="3"),
            ScalarFilter(column="total", op="lt", value="10"),
        ],
        sort=[Sort(column="placed", descending=True)],
    )
    assert made.operation == "query"
    assert made.params["KeyConditionExpression"] == "#n0 = :v0 AND #n1 > :v1"
    assert made.params["FilterExpression"] == "#n2 < :v2"
    assert made.params["ScanIndexForward"] is False
    assert made.params["ExpressionAttributeValues"][":v1"] == {"N": "3"}


def test_a_global_index_projecting_everything_is_queried_by_its_key() -> None:
    made = plan(_facts(), filters=[ScalarFilter(column="status", op="eq", value="x")], sort=[])
    assert (made.operation, made.index, made.params["IndexName"]) == ("query", "by_status", "by_status")
    # An index projecting only keys would show items missing their attributes.
    keys_only = plan(_facts(), filters=[ScalarFilter(column="region", op="eq", value="eu")], sort=[])
    assert keys_only.operation == "scan"


def test_without_the_key_a_scan_filters_and_never_sorts() -> None:
    made = plan(_facts(), filters=[ScalarFilter(column="total", op="gte", value="2")], sort=[])
    assert made.operation == "scan" and made.params["FilterExpression"] == "#n0 >= :v0"
    with pytest.raises(ValueError, match="sorts only by the sort key"):
        plan(_facts(), filters=[], sort=[Sort(column="placed")])


def test_an_unknown_attribute_or_a_wrong_operator_is_refused() -> None:
    with pytest.raises(ValueError, match="no column"):
        plan(_facts(), filters=[ScalarFilter(column="x) OR (y", op="eq", value="1")], sort=[])
    with pytest.raises(ValueError, match="Cannot filter"):
        plan(_facts(), filters=[ScalarFilter(column="total", op="contains", value="1")], sort=[])
    with pytest.raises(ValueError, match="sort key"):
        plan(
            _facts(),
            filters=[ScalarFilter(column="customer", op="eq", value="a"), ScalarFilter(column="placed", op="ne", value="1")],
            sort=[],
        )


def test_the_key_comes_first_then_index_keys_then_what_items_hold() -> None:
    names = [one.name for one in _facts().fields]
    assert names == ["customer", "placed", "status", "region", "total"]


async def test_the_catalog_is_the_region_s_tables_then_its_reports(stand: Stand, local: DynamodbAdapter) -> None:
    orders = stand.orders()
    nodes = await local.list_children(None)
    names = [node.name for node in nodes]
    assert orders in names and names[-1] == "Region"
    reports = await local.list_children("\\region")
    assert [node.id for node in reports] == ["\\region/tables", "\\region/capacity", "\\region/indexes", "\\region/limits"]
    [found] = await local.path_to(orders)
    assert found.kind == "table" and found.row_count_estimate == 25
    with pytest.raises(NodeNotFound):
        await local.path_to(stand.name("missing"))


async def test_the_model_has_the_key_and_both_kinds_of_index(stand: Stand, local: DynamodbAdapter) -> None:
    orders = stand.orders()
    model = await local.relation_model(orders)
    assert [one.name for one in model.columns][:4] == ["customer", "placed", "status", "total"]
    assert {one.name for one in model.columns} >= {"tags", "meta"}
    assert model.constraints[0].columns == ["customer", "placed"]  # type: ignore[union-attr]  # the one constraint is the key
    assert {(one.name, one.method) for one in model.indexes} == {("by_status", "global"), ("by_total", "local")}
    assert model.row_estimate == 25
    assert not model.column_changes_supported


async def test_a_scan_pages_by_its_keys_and_says_what_it_cost(stand: Stand, local: DynamodbAdapter) -> None:
    orders = stand.orders()
    seen: list[str | None] = []
    for offset in (0, 10, 20):
        page = await local.fetch(_request(orders, limit=10, offset=offset))
        placed = [one.name for one in page.columns].index("placed")
        seen += [row[placed] for row in page.rows]
        assert page.cost is not None and "Scan" in (page.cost.note or "")
        assert page.has_more == (offset < 20)
    assert sorted(seen, key=lambda value: int(value or 0)) == [str(index) for index in range(25)]
    columns = {one.name: one for one in page.columns}
    assert columns["tags"].type.sql == "String Set"
    assert columns["meta"].type.category == "json"


async def test_a_query_by_the_key_sorts_by_the_sort_key(stand: Stand, local: DynamodbAdapter) -> None:
    orders = stand.orders()
    page = await local.fetch(
        _request(
            orders,
            filters=[{"column": "customer", "op": "eq", "value": "c1"}, {"column": "placed", "op": "lt", "value": "20"}],
            sort=[{"column": "placed", "descending": True}],
        )
    )
    placed = [one.name for one in page.columns].index("placed")
    assert [row[placed] for row in page.rows] == ["19", "16", "13", "10", "7", "4", "1"]
    assert page.cost is not None and "Queried by the key" in (page.cost.note or "")


async def test_filters_on_sets_maps_and_absence(stand: Stand, local: DynamodbAdapter) -> None:
    orders = stand.orders()
    tagged = await local.fetch(_request(orders, filters=[{"column": "tags", "op": "contains", "value": "t7"}]))
    assert len(tagged.rows) == 1
    by_status = await local.fetch(_request(orders, filters=[{"column": "status", "op": "eq", "value": "open"}]))
    assert len(by_status.rows) == 12 and "by_status" in (by_status.cost.note or "")  # type: ignore[union-attr]  # a query says its cost
    none = await local.fetch(_request(orders, filters=[{"column": "status", "op": "is_null"}]))
    assert none.rows == []


async def test_a_page_too_deep_is_refused(stand: Stand, local: DynamodbAdapter) -> None:
    orders = stand.orders()
    with pytest.raises(ValueError, match="deep"):
        await local.fetch(_request(orders, offset=DEPTH_CEILING, limit=10))


async def test_a_report_lists_the_tables_with_their_sizes(stand: Stand, local: DynamodbAdapter) -> None:
    orders = stand.orders()
    page = await local.fetch(_request("\\region/tables", filters=[{"column": "table", "op": "eq", "value": orders}]))
    [row] = page.rows
    assert row[:4] == [orders, "ACTIVE", "customer (S) + placed (N)", "on-demand"]
    assert row[4] == "25"
    indexes = await local.fetch(_request("\\region/indexes", filters=[{"column": "table", "op": "eq", "value": orders}]))
    assert {row[1] for row in indexes.rows} == {"by_status", "by_total"}
    limits = await local.fetch(_request("\\region/limits"))
    assert len(limits.rows) == 4


async def test_the_definition_is_describe_table_with_ttl(stand: Stand, local: DynamodbAdapter) -> None:
    orders = stand.orders()
    content = await local.read_content(ContentRequest(node_id=orders, representation="tree"))
    assert isinstance(content, JsonContent)
    assert "KeySchema" in content.model_dump_json()
    summary = await local.node_summary(orders)
    assert summary.contents is not None and summary.contents.row_estimate == 25  # type: ignore[union-attr]  # a table's summary


async def test_the_check_says_dynamodb_local_answers(local: DynamodbAdapter) -> None:
    result = await local.check_connection()
    assert result.ok
    nobody = await adapter("http://127.0.0.1:9").check_connection()
    assert not nobody.ok and nobody.error_kind == "network"


async def test_an_empty_local_region_is_us_east_1(stand: Stand) -> None:
    from pathlib import Path as _Path

    from app.adapters.dynamodb.options import DynamodbLocal
    from app.adapters.registry import AdapterContext

    orders = stand.orders()
    empty = DynamodbAdapter(DynamodbLocal(endpoint=stand.url, region=""), AdapterContext(home_dir=_Path(".")))
    assert orders in [node.name for node in await empty.list_children(None)]
