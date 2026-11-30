"""Items read and changed whole, in DynamoDB's own JSON (D519). Against
DynamoDB Local."""

import json

import pytest

from app.adapters.documents import (
    DocumentChangeRequest,
    DocumentInsertRequest,
    DocumentsRequest,
    DocumentText,
)
from app.adapters.dynamodb.adapter import DynamodbAdapter
from app.adapters.protocol import AdapterError
from app.adapters.update import RowConflict
from tests.adapters.dynamodb_stand import Stand


async def _first(local: DynamodbAdapter, table: str, customer: str = "c1") -> tuple[str, dict]:  # type: ignore[type-arg]  # the item as JSON
    page = await local.read_documents(
        DocumentsRequest(node_id=table, limit=5, filters=[{"column": "customer", "op": "eq", "value": customer}])
    )
    item = page.items[0]
    assert item.row_handle is not None
    return item.row_handle, json.loads(item.text)


async def test_a_page_is_items_in_dynamodb_json_with_the_read_s_cost(stand: Stand, local: DynamodbAdapter) -> None:
    orders = stand.orders()
    page = await local.read_documents(
        DocumentsRequest(node_id=orders, limit=3, filters=[{"column": "customer", "op": "eq", "value": "c2"}], sort=[{"column": "placed", "descending": True}])
    )
    assert page.notation == "dynamodb_json" and page.has_more
    first = json.loads(page.items[0].text)
    assert first["placed"] == {"N": "23"} and first["tags"]["SS"] == sorted(first["tags"]["SS"])
    assert first["meta"]["M"]["note"] == {"S": "x"}
    assert page.items[0].title == "c2 · 23"
    assert page.notice is not None and "Queried by the key" in page.notice
    scanned = await local.read_documents(DocumentsRequest(node_id=orders, limit=5))
    assert scanned.notice is not None and "Scan" in scanned.notice


async def test_only_what_differs_is_written_and_a_set_inside_a_map_is_kept(stand: Stand, local: DynamodbAdapter) -> None:
    orders = stand.orders()
    handle, item = await _first(local, orders)
    item["meta"] = {"M": {"codes": {"NS": ["3", "1"]}, "blob": {"B": "AP8="}}}
    item["total"] = {"N": "10.50"}
    del item["status"]
    changed = await local.change_document(
        DocumentChangeRequest(node_id=orders, row_handle=handle, change=DocumentText(text=json.dumps(item)))
    )
    assert changed.changed == 3
    stored = stand.client.get_item(TableName=orders, Key={"customer": item["customer"], "placed": item["placed"]})["Item"]
    assert sorted(stored["meta"]["M"]["codes"]["NS"]) == ["1", "3"]
    assert stored["meta"]["M"]["blob"] == {"B": b"\x00\xff"}
    assert "status" not in stored
    same = await local.change_document(
        DocumentChangeRequest(node_id=orders, row_handle=changed.item.row_handle or "", change=DocumentText(text=changed.item.text))
    )
    assert same.changed == 0


async def test_the_key_stays_and_a_stale_item_is_a_conflict(stand: Stand, local: DynamodbAdapter) -> None:
    orders = stand.orders()
    handle, item = await _first(local, orders)
    moved = {**item, "placed": {"N": "999"}}
    with pytest.raises(ValueError, match="part of the key"):
        await local.change_document(DocumentChangeRequest(node_id=orders, row_handle=handle, change=DocumentText(text=json.dumps(moved))))
    stand.client.update_item(
        TableName=orders,
        Key={"customer": item["customer"], "placed": item["placed"]},
        UpdateExpression="SET #n = :v",
        ExpressionAttributeNames={"#n": "status"},
        ExpressionAttributeValues={":v": {"S": "elsewhere"}},
    )
    with pytest.raises(RowConflict):
        await local.change_document(DocumentChangeRequest(node_id=orders, row_handle=handle, change=DocumentText(text=json.dumps(item))))


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("[1]", "object of attributes"),
        ('{"customer": "c1"}', "DynamoDB JSON"),
        ('{"n": {"N": 1}}', "DynamoDB JSON"),
        ('{"s": {"SS": []}}', "DynamoDB JSON"),
        ('{"s": {"SS": ["a", "a"]}}', "DynamoDB JSON"),
        ("{nope", "not valid JSON"),
    ],
)
async def test_text_that_is_not_an_item_is_refused(stand: Stand, local: DynamodbAdapter, text: str, said: str) -> None:
    table = stand.plain()
    with pytest.raises(ValueError, match=said):
        await local.insert_document(DocumentInsertRequest(node_id=table, text=text))


async def test_a_clone_with_its_key_changed_is_added_and_never_replaces(stand: Stand, local: DynamodbAdapter) -> None:
    orders = stand.orders()
    _, item = await _first(local, orders)
    with pytest.raises(AdapterError, match="already there"):
        await local.insert_document(DocumentInsertRequest(node_id=orders, text=json.dumps(item)))
    clone = {**item, "customer": {"S": "clone"}}
    added = await local.insert_document(DocumentInsertRequest(node_id=orders, text=json.dumps(clone)))
    assert added.item.title is not None and added.item.title.startswith("clone · ")
    with pytest.raises(ValueError, match="needs its key"):
        await local.insert_document(DocumentInsertRequest(node_id=orders, text='{"customer": {"S": "x"}}'))
