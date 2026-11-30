"""A table's items read and changed whole, as DynamoDB's own JSON (D519).

A page is the grid's own read (D513) — Query or Scan, the same filters, order
and paging — each item written as `aws dynamodb get-item` writes it: every
value an object of one type name, `{"S": "text"}`, `{"N": "1.50"}`,
`{"SS": [...]}`, `{"M": {...}}`. Nothing is lost on the way back, so a set, a
number's digits and bytes inside a list or map are kept, which the grid's
plain JSON cannot do (D514).

A change compares the edited item with the item as it is stored, attribute by
attribute, and writes only what differs, under the condition that the item
is still the one read (D514). The key is never changed. A new item is put so
that it replaces none, a clone with a key changed included.
"""

import json
from collections.abc import Mapping
from typing import Any

from app.adapters import jsontext
from app.adapters.content import json_tree
from app.adapters.documents import (
    DocumentChanged,
    DocumentChangeRequest,
    DocumentInserted,
    DocumentInsertRequest,
    DocumentItem,
    DocumentsPage,
    DocumentsRequest,
    DocumentText,
)
from app.adapters.dynamodb.fetch import DynamodbFetch, Spent, cost_note, read_items
from app.adapters.dynamodb.relation import DynamodbRelation
from app.adapters.dynamodb.rows import handle_of, key_of
from app.adapters.dynamodb.tables import TableFacts
from app.adapters.dynamodb.update import DynamodbUpdate
from app.adapters.dynamodb.values import (
    Attribute,
    from_typed_json,
    read_cell,
    typed_json,
)
from app.core.translation import say

# The most of one item's text drawn and edited; past it, the beginning is
# shown. An item is at most 400 KB, and its JSON a little more.
MAX_DOCUMENT_BYTES = 1024 * 1024

type Item = dict[str, Attribute]


def item_text(item: Mapping[str, Mapping[str, Any]]) -> str:
    return json.dumps({name: typed_json(value) for name, value in item.items()}, ensure_ascii=False, indent=2)


def title_of(facts: TableFacts, item: Mapping[str, Mapping[str, Any]]) -> str:
    """The key's values, as one line: what the item is known by."""
    return " · ".join(read_cell(item.get(name)) or "" for name in facts.key_names)


def document_item(facts: TableFacts, item: Mapping[str, Mapping[str, Any]]) -> DocumentItem:
    text = item_text(item)
    encoded = text.encode()
    title = title_of(facts, item)
    if len(encoded) > MAX_DOCUMENT_BYTES:
        return DocumentItem(
            row_handle=handle_of(facts, item),
            title=title,
            text=encoded[:MAX_DOCUMENT_BYTES].decode(errors="ignore"),
            truncated=True,
        )
    return DocumentItem(row_handle=handle_of(facts, item), title=title, text=text, value=json_tree(jsontext.load(text)))


def parsed_item(text: str) -> Item:
    """An item written in DynamoDB's JSON, or a refusal saying what is wrong."""
    try:
        loaded = json.loads(text)
    except ValueError:
        raise ValueError(say("That is not valid JSON")) from None
    if not isinstance(loaded, dict):
        raise ValueError(say("An item is a JSON object of attributes"))
    item: Item = {}
    for name, value in loaded.items():
        try:
            item[str(name)] = from_typed_json(value)
        except ValueError:
            raise ValueError(
                say(
                    '"{name}" is not a value in DynamoDB JSON, such as {example}',
                    name=name,
                    example='{"S": "text"} or {"N": "1"}',
                )
            ) from None
    return item


def _same(before: Mapping[str, Any], after: Mapping[str, Any]) -> bool:
    return bool(typed_json(before) == typed_json(after))


def differences(before: Item, after: Item) -> dict[str, Attribute | None]:
    """Each attribute to set, and each to remove (None), so `before` reads as `after`."""
    changes: dict[str, Attribute | None] = {
        name: value for name, value in after.items() if name not in before or not _same(before[name], value)
    }
    changes.update({name: None for name in before if name not in after})
    return changes


class DynamodbDocuments:
    def __init__(self, relation: DynamodbRelation, fetch: DynamodbFetch, update: DynamodbUpdate, call: Any) -> None:
        self._relation = relation
        self._fetch = fetch
        self._update = update
        self._call = call

    async def read_documents(self, request: DocumentsRequest) -> DocumentsPage:
        facts, prepared = await self._fetch.plan(request.node_id, request.filters, request.sort)
        spent = Spent()
        items, has_more = await read_items(self._call, self._fetch.tokens, prepared, request.offset, request.limit, spent)
        return DocumentsPage(
            items=[document_item(facts, item) for item in items],
            has_more=has_more,
            offset=request.offset,
            change_supported=True,
            insert_supported=True,
            notation="dynamodb_json",
            notice=cost_note(prepared, facts, spent, len(items)).note,
        )

    async def insert_document(self, request: DocumentInsertRequest) -> DocumentInserted:
        facts = await self._relation.facts(request.node_id, sample=False)
        item = parsed_item(request.text)
        await self._update.put_new(facts, item)
        return DocumentInserted(item=document_item(facts, item))

    async def change_document(self, request: DocumentChangeRequest) -> DocumentChanged:
        facts = await self._relation.facts(request.node_id, sample=False)
        key, item = await self._update.current(facts, request.row_handle)
        change = request.change
        if not isinstance(change, DocumentText):
            raise ValueError(say("An item is changed by its whole text"))
        edited = parsed_item(change.text)
        for name in facts.key_names:
            if name in edited and not _same(edited[name], key[name]):
                raise ValueError(say('"{column}" is part of the key; an item is named by its key', column=name))
        # A key left out of the text is the item's still.
        edited = {**{name: key[name] for name in facts.key_names}, **edited}
        changes = differences(item, edited)
        if changes:
            item = await self._update.write(facts, key, item, changes)
        if key_of(facts, item) is None:
            raise ValueError(say("The row handle is not valid for this relation"))
        return DocumentChanged(changed=len(changes), item=document_item(facts, item))
