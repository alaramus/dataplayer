"""Changing, adding and deleting items, each by its key (D514).

A change reads the item again by its key with a strongly consistent GetItem
and goes on only if it digests as the item read; the write then holds a
condition that every attribute read is still the value read, so an item
changed in between is not written. An item of more attributes than one
condition may name is held to the attributes the change touches.

A new item is put with `attribute_not_exists` on its partition key, so it
never replaces one. A block of new items goes in by TransactWriteItems,
a hundred at a time; a later hundred refused takes the earlier ones out again.
A cell emptied removes its attribute. The key is never changed: an item is
named by it.
"""

from collections.abc import Mapping
from typing import Any

from app.adapters.aws_api import Refused
from app.adapters.dynamodb.expressions import Placeholders, all_equal, joined
from app.adapters.dynamodb.fetch import columns_of
from app.adapters.dynamodb.relation import DynamodbRelation
from app.adapters.dynamodb.rows import digest, handle_of, key_of, read_handle
from app.adapters.dynamodb.session import DynamodbSession
from app.adapters.dynamodb.tables import TableFacts
from app.adapters.dynamodb.values import Attribute, Tag, parsed, plain_only, read_cell
from app.adapters.fetch import FetchColumn
from app.adapters.protocol import AdapterError
from app.adapters.update import (
    CellsRejected,
    CellsUpdated,
    DeleteRowsRequest,
    DeleteRowsResult,
    InsertRowRequest,
    InsertRowResult,
    InsertRowsRequest,
    InsertRowsResult,
    RejectedCell,
    RejectedValue,
    RowConflict,
    RowsInserted,
    UpdateCellRequest,
    UpdateCellResult,
    UpdateCellsRequest,
    UpdateCellsResult,
    UpdatedRow,
    ValuesRejected,
)
from app.core.translation import say

_CONDITION_FAILED = "ConditionalCheckFailedException"
_CANCELLED = "TransactionCanceledException"
# Items TransactWriteItems takes at most.
TRANSACTION_AT_MOST = 100
# A condition expression is at most 4 KB; past this many attributes the
# condition names only the ones a change touches.
WHOLE_CONDITION_AT_MOST = 150

type Item = dict[str, Attribute]


def values_of(item: Mapping[str, Any], columns: list[FetchColumn]) -> list[str | None]:
    return [read_cell(item.get(column.name)) for column in columns]


def written(text: str | None, tag: Tag) -> Attribute | None:
    """What a cell typed in is stored as; None removes the attribute."""
    if text is None:
        return None
    return parsed(text, tag)


class DynamodbUpdate:
    def __init__(self, session: DynamodbSession, relation: DynamodbRelation) -> None:
        self._session = session
        self._relation = relation

    async def _target(self, node_id: str) -> tuple[TableFacts, list[FetchColumn], dict[str, Tag]]:
        facts = await self._relation.facts(node_id)
        columns, tags = columns_of(facts)
        return facts, columns, tags

    @staticmethod
    def _column(facts: TableFacts, columns: list[FetchColumn], name: str, *, editing: bool) -> FetchColumn:
        for column in columns:
            if column.name == name:
                if editing and name in facts.key_names:
                    raise ValueError(
                        say('"{column}" is part of the key; an item is named by its key', column=name)
                    )
                return column
        raise ValueError(say('Relation has no column "{column}"', column=name))

    async def _current(self, facts: TableFacts, key: Item) -> Item | None:
        answer = await self._session.call(
            "get_item", {"TableName": facts.name, "Key": key, "ConsistentRead": True}
        )
        found = answer.get("Item")
        return dict(found) if isinstance(found, dict) else None

    def _unchanged(self, item: Item, touched: list[str], places: Placeholders) -> str:
        if len(item) <= WHOLE_CONDITION_AT_MOST:
            return all_equal(item, places)
        held = {name: item[name] for name in touched if name in item}
        absent = [f"attribute_not_exists({places.name(name)})" for name in touched if name not in item]
        return joined([all_equal(held, places), *absent] if held else absent)

    async def current(self, facts: TableFacts, handle: str) -> tuple[Item, Item]:
        """The key a handle names and the item, if it is still the item read."""
        key, version = read_handle(facts, handle)
        item = await self._current(facts, key)
        if item is None or digest(item) != version:
            raise RowConflict()
        return key, item

    async def write(self, facts: TableFacts, key: Item, item: Item, changes: dict[str, Attribute | None]) -> Item:
        """Set and remove attributes of the item read, under the condition that
        it is still that item; the item as it is now."""
        places = Placeholders()
        sets = [f"{places.name(name)} = {places.value(value)}" for name, value in changes.items() if value is not None]
        removes = [places.name(name) for name, value in changes.items() if value is None]
        expression = " ".join(
            part
            for part in (
                f"SET {', '.join(sets)}" if sets else "",
                f"REMOVE {', '.join(removes)}" if removes else "",
            )
            if part
        )
        condition = self._unchanged(item, list(changes), places)
        try:
            answer = await self._session.call(
                "update_item",
                {
                    "TableName": facts.name,
                    "Key": key,
                    "UpdateExpression": expression,
                    "ConditionExpression": condition,
                    "ReturnValues": "ALL_NEW",
                    **places.params(),
                },
                passing=(_CONDITION_FAILED,),
            )
        except Refused:
            raise RowConflict() from None
        return dict(answer.get("Attributes") or {})

    async def _changed(
        self, facts: TableFacts, columns: list[FetchColumn], handle: str, changes: dict[str, Attribute | None]
    ) -> UpdatedRow:
        key, item = await self.current(facts, handle)
        for name in changes:
            if name in item and not plain_only(item[name]):
                raise ValueError(
                    say(
                        '"{column}" holds a set or bytes inside; change it as a document or with PartiQL',
                        column=name,
                    )
                )
        now = await self.write(facts, key, item, changes)
        return UpdatedRow(row_handle=handle_of(facts, now) or handle, values=values_of(now, columns))

    async def put_new(self, facts: TableFacts, item: Item) -> None:
        """An item that replaces none: one of its key already there is refused."""
        if key_of(facts, item) is None:
            raise ValueError(say("A new item needs its key: {names}", names=", ".join(facts.key_names)))
        try:
            await self._session.call("put_item", self._put(facts, item), passing=(_CONDITION_FAILED,))
        except Refused:
            raise AdapterError("config", say("An item with this key is already there")) from None

    async def update_cell(self, request: UpdateCellRequest) -> UpdateCellResult:
        facts, columns, tags = await self._target(request.node_id)
        column = self._column(facts, columns, request.column, editing=True)
        read_handle(facts, request.row_handle)
        try:
            value = written(request.value, tags[column.name])
        except ValueError:
            raise ValueError(say("That value cannot be read as {sql}", sql=column.type.sql)) from None
        row = await self._changed(facts, columns, request.row_handle, {column.name: value})
        return UpdateCellResult(values=row.values, row_handle=row.row_handle)

    async def update_cells(self, request: UpdateCellsRequest) -> UpdateCellsResult:
        facts, columns, tags = await self._target(request.node_id)
        edits: list[dict[str, Attribute | None]] = []
        rejected: list[RejectedCell] = []
        for index, row in enumerate(request.rows):
            read_handle(facts, row.row_handle)
            changes: dict[str, Attribute | None] = {}
            for cell in row.cells:
                column = self._column(facts, columns, cell.column, editing=True)
                try:
                    changes[column.name] = written(cell.value, tags[column.name])
                except ValueError:
                    rejected.append(RejectedCell(row=index, column=column.name))
            edits.append(changes)
        if rejected:
            return CellsRejected(cells=rejected)
        updated = [
            await self._changed(facts, columns, row.row_handle, changes)
            for row, changes in zip(request.rows, edits, strict=True)
        ]
        return CellsUpdated(rows=updated)

    def _items(
        self, facts: TableFacts, columns: list[FetchColumn], tags: dict[str, Tag], names: list[str], rows: list[list[str | None]]
    ) -> tuple[list[Item], list[RejectedValue]]:
        """New items of the values given; a value left empty is no attribute."""
        named = [self._column(facts, columns, name, editing=False) for name in names]
        items: list[Item] = []
        rejected: list[RejectedValue] = []
        for index, row in enumerate(rows):
            item: Item = {}
            for column, text in zip(named, row, strict=True):
                if text is None:
                    continue
                try:
                    item[column.name] = parsed(text, tags[column.name])
                except ValueError:
                    rejected.append(RejectedValue(row=index, column=column.name, value=text[:200]))
            items.append(item)
        missing = [name for name in facts.key_names if name not in names]
        if missing or any(key_of(facts, item) is None for item in items):
            raise ValueError(say("A new item needs its key: {names}", names=", ".join(facts.key_names)))
        return items, rejected

    def _put(self, facts: TableFacts, item: Item) -> dict[str, Any]:
        places = Placeholders()
        return {
            "TableName": facts.name,
            "Item": item,
            "ConditionExpression": f"attribute_not_exists({places.name(facts.partition.name)})",
            **places.params(),
        }

    async def insert_row(self, request: InsertRowRequest) -> InsertRowResult:
        facts, columns, tags = await self._target(request.node_id)
        [item], rejected = self._items(
            facts, columns, tags, [one.column for one in request.values], [[one.value for one in request.values]]
        )
        if rejected:
            column = self._column(facts, columns, rejected[0].column, editing=False)
            raise ValueError(say("That value cannot be read as {sql}", sql=column.type.sql))
        await self.put_new(facts, item)
        return InsertRowResult(values=values_of(item, columns), row_handle=handle_of(facts, item))

    async def insert_rows(self, request: InsertRowsRequest) -> InsertRowsResult:
        facts, columns, tags = await self._target(request.node_id)
        items, rejected = self._items(facts, columns, tags, request.columns, request.rows)
        if rejected:
            return ValuesRejected(cells=rejected)
        keys = [key_of(facts, item) for item in items]
        if len({digest(key) for key in keys if key is not None}) != len(items):
            raise ValueError(say("Two new items have the same key"))
        put: list[Item] = []
        for start in range(0, len(items), TRANSACTION_AT_MOST):
            chunk = items[start : start + TRANSACTION_AT_MOST]
            try:
                await self._session.call(
                    "transact_write_items",
                    {"TransactItems": [{"Put": self._put(facts, item)} for item in chunk]},
                    passing=(_CANCELLED,),
                )
            except Refused:
                await self._taken_out(facts, put)
                raise AdapterError(
                    "config", say("An item with one of these keys is already there; nothing was added")
                ) from None
            except AdapterError:
                await self._taken_out(facts, put)
                raise
            put += chunk
        return RowsInserted(inserted=len(items))

    async def _taken_out(self, facts: TableFacts, items: list[Item]) -> None:
        for item in items:
            key = key_of(facts, item)
            if key is not None:
                await self._session.call("delete_item", {"TableName": facts.name, "Key": key})

    async def delete_rows(self, request: DeleteRowsRequest) -> DeleteRowsResult:
        facts, _, _ = await self._target(request.node_id)
        named = [read_handle(facts, handle) for handle in request.row_handles]
        deleted = 0
        for key, version in named:
            item = await self._current(facts, key)
            if item is None or digest(item) != version:
                raise RowConflict()
            places = Placeholders()
            try:
                await self._session.call(
                    "delete_item",
                    {
                        "TableName": facts.name,
                        "Key": key,
                        "ConditionExpression": self._unchanged(item, [], places)
                        or f"attribute_exists({places.name(facts.partition.name)})",
                        **places.params(),
                    },
                    passing=(_CONDITION_FAILED,),
                )
            except Refused:
                raise RowConflict() from None
            deleted += 1
        return DeleteRowsResult(deleted=deleted)
