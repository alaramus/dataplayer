"""Items changed, added and deleted by their key, only while they are the item
read (D514). Against DynamoDB Local."""

import pytest

from app.adapters.dynamodb.adapter import DynamodbAdapter
from app.adapters.fetch import FetchRequest
from app.adapters.protocol import AdapterError
from app.adapters.update import (
    CellsRejected,
    CellsUpdated,
    DeleteRowsRequest,
    InsertRowRequest,
    InsertRowsRequest,
    RowConflict,
    RowsInserted,
    UpdateCellRequest,
    UpdateCellsRequest,
)
from tests.adapters.dynamodb_stand import Stand


async def _page(adapter: DynamodbAdapter, table: str, customer: str) -> tuple[list[str], list[list[str | None]], list[str | None]]:
    page = await adapter.fetch(
        FetchRequest(node_id=table, filters=[{"column": "customer", "op": "eq", "value": customer}])
    )
    return [one.name for one in page.columns], page.rows, page.row_handles


async def test_a_cell_is_changed_and_an_emptied_one_removed(stand: Stand, local: DynamodbAdapter) -> None:
    orders = stand.orders()
    names, rows, handles = await _page(local, orders, "c1")
    assert handles[0] is not None
    changed = await local.update_cell(
        UpdateCellRequest(node_id=orders, row_handle=handles[0], column="total", value="99.25")
    )
    assert changed.values[names.index("total")] == "99.25"
    removed = await local.update_cell(
        UpdateCellRequest(node_id=orders, row_handle=changed.row_handle, column="status", value=None)
    )
    assert removed.values[names.index("status")] is None
    item = stand.client.get_item(TableName=orders, Key={"customer": {"S": "c1"}, "placed": {"N": rows[0][1]}})["Item"]
    assert item["total"] == {"N": "99.25"} and "status" not in item


async def test_an_item_changed_since_it_was_read_is_not_written(stand: Stand, local: DynamodbAdapter) -> None:
    orders = stand.orders()
    _, rows, handles = await _page(local, orders, "c2")
    stand.client.update_item(
        TableName=orders,
        Key={"customer": {"S": "c2"}, "placed": {"N": rows[0][1]}},
        UpdateExpression="SET #n = :v",
        ExpressionAttributeNames={"#n": "status"},
        ExpressionAttributeValues={":v": {"S": "elsewhere"}},
    )
    assert handles[0] is not None
    with pytest.raises(RowConflict):
        await local.update_cell(UpdateCellRequest(node_id=orders, row_handle=handles[0], column="total", value="1"))
    with pytest.raises(RowConflict):
        await local.delete_rows(DeleteRowsRequest(node_id=orders, row_handles=[handles[0]]))


async def test_the_key_is_never_edited_and_a_bad_value_is_named(stand: Stand, local: DynamodbAdapter) -> None:
    orders = stand.orders()
    _, _, handles = await _page(local, orders, "c0")
    assert handles[0] is not None and handles[1] is not None
    with pytest.raises(ValueError, match="part of the key"):
        await local.update_cell(UpdateCellRequest(node_id=orders, row_handle=handles[0], column="placed", value="7"))
    rejected = await local.update_cells(
        UpdateCellsRequest(
            node_id=orders,
            rows=[
                {"row_handle": handles[0], "cells": [{"column": "total", "value": "lots"}]},
                {"row_handle": handles[1], "cells": [{"column": "tags", "value": '["a", "b"]'}]},
            ],
        )
    )
    assert isinstance(rejected, CellsRejected) and [cell.row for cell in rejected.cells] == [0]
    done = await local.update_cells(
        UpdateCellsRequest(node_id=orders, rows=[{"row_handle": handles[1], "cells": [{"column": "tags", "value": '["a", "b"]'}]}])
    )
    assert isinstance(done, CellsUpdated)


async def test_a_new_item_needs_its_key_and_never_replaces_one(stand: Stand, local: DynamodbAdapter) -> None:
    orders = stand.orders()
    made = await local.insert_row(
        InsertRowRequest(
            node_id=orders,
            values=[{"column": "customer", "value": "new"}, {"column": "placed", "value": "1"}, {"column": "total", "value": "5"}],
        )
    )
    assert made.row_handle is not None
    with pytest.raises(AdapterError, match="already there"):
        await local.insert_row(
            InsertRowRequest(node_id=orders, values=[{"column": "customer", "value": "new"}, {"column": "placed", "value": "1"}])
        )
    with pytest.raises(ValueError, match="needs its key"):
        await local.insert_row(InsertRowRequest(node_id=orders, values=[{"column": "customer", "value": "x"}]))


async def test_a_block_goes_in_whole_or_not_at_all(stand: Stand, local: DynamodbAdapter) -> None:
    table = stand.plain()
    rows = [[f"id{index}", str(index)] for index in range(150)]
    stand.client.put_item(TableName=table, Item={"id": {"S": "seed"}, "n": {"N": "0"}})
    added = await local.insert_rows(InsertRowsRequest(node_id=table, columns=["id", "n"], rows=rows))
    assert isinstance(added, RowsInserted) and added.inserted == 150
    clash = [[f"x{index}", "1"] for index in range(120)] + [["id3", "1"]]
    with pytest.raises(AdapterError, match="nothing was added"):
        await local.insert_rows(InsertRowsRequest(node_id=table, columns=["id", "n"], rows=clash))
    assert stand.client.scan(TableName=table, Select="COUNT")["Count"] == 151


async def test_items_are_deleted_by_their_handles(stand: Stand, local: DynamodbAdapter) -> None:
    orders = stand.orders()
    _, rows, handles = await _page(local, orders, "c0")
    deleted = await local.delete_rows(
        DeleteRowsRequest(node_id=orders, row_handles=[handle for handle in handles[:2] if handle])
    )
    assert deleted.deleted == 2
    _, after, _ = await _page(local, orders, "c0")
    assert len(after) == len(rows) - 2
