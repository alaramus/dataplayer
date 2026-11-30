"""A table's items as rows, a page at a time (D513).

A Query when the filters fix a partition key with `=`: the table's own, else
that of a global index projecting every attribute. Its sort key's conditions
become the key condition and the rest the filter. Without one, a Scan, which
reads the whole table in order and bills for every item it reads, filtered or
not; the page says what it cost and how to Query instead. Only a Query sorts,
and only by its sort key.

Pages are walked by LastEvaluatedKey, kept per question (`page_tokens`), with
a ceiling on how deep and how many requests one page may take.
"""

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Literal

from app.adapters.dynamodb.expressions import (
    Placeholders,
    condition,
    joined,
    key_condition,
)
from app.adapters.dynamodb.relation import DynamodbRelation
from app.adapters.dynamodb.rows import handle_of
from app.adapters.dynamodb.session import DynamodbSession
from app.adapters.dynamodb.tables import KeyPart, TableFacts
from app.adapters.dynamodb.values import (
    Tag,
    column_type,
    from_typed_json,
    operators,
    read_cell,
    tag_of,
    typed_json,
)
from app.adapters.fetch import (
    FetchColumn,
    FetchRequest,
    FetchResult,
    Filter,
    PageCost,
    ScalarFilter,
    Sort,
)
from app.adapters.page_tokens import Tokens, walk
from app.core.translation import say

# How deep a page may reach, walked a page of keys at a time.
DEPTH_CEILING = 10_000
# Requests one page may spend: a filter matching little answers many short pages.
CALLS_AT_MOST = 40
_KEY_OPS = frozenset({"eq", "gt", "gte", "lt", "lte", "starts_with"})

Operation = Literal["query", "scan"]


@dataclass(frozen=True)
class Plan:
    """One validated read: which operation, on what, with which expressions."""

    operation: Operation
    params: dict[str, Any]
    columns: list[FetchColumn]
    tags: dict[str, Tag]
    index: str | None

    def question(self) -> str:
        """The read as one string, for the tokens kept per question."""
        return json.dumps([self.operation, _jsonable(self.params)], sort_keys=True)


def _jsonable(value: Any) -> Any:
    if isinstance(value, dict):
        if len(value) == 1 and tag_of(value) is not None:
            return typed_json(value)
        return {str(name): _jsonable(item) for name, item in value.items()}
    if isinstance(value, list):
        return [_jsonable(item) for item in value]
    return value


def columns_of(facts: TableFacts) -> tuple[list[FetchColumn], dict[str, Tag]]:
    columns: list[FetchColumn] = []
    tags: dict[str, Tag] = {}
    sort_keys = {facts.sort.name} if facts.sort else set()
    sort_keys |= {index.sort.name for index in facts.indexes if index.sort is not None}
    for sampled in facts.fields:
        tag: Tag = sampled.tag or "mixed"
        tags[sampled.name] = tag
        keyed = sampled.name in facts.key_names
        columns.append(
            FetchColumn(
                name=sampled.name,
                type=column_type(sampled.tag),
                sortable=sampled.name in sort_keys,
                filter_operators=operators(tag),
                nullable=not keyed and (not sampled.everywhere or sampled.tag is None),
                insert_required=keyed,
            )
        )
    return columns, tags


def _key_set(facts: TableFacts, filters: list[Filter]) -> tuple[str | None, tuple[KeyPart, ...]] | None:
    """The table, or a global index projecting everything, whose partition key
    one filter fixes with `=`; None for a Scan."""
    fixed = {one.column for one in filters if isinstance(one, ScalarFilter) and one.op == "eq"}
    if facts.partition.name in fixed:
        local = [
            index
            for index in facts.indexes
            if index.kind == "local"
            and index.sort is not None
            and index.projection == "ALL"
            and facts.sort is not None
            and not any(one.column == facts.sort.name for one in filters)
            and any(one.column == index.sort.name for one in filters)
        ]
        if local:
            return local[0].name, local[0].keys
        return None, facts.keys
    for index in facts.indexes:
        if (
            index.kind == "global"
            and index.projection == "ALL"
            and index.status in (None, "ACTIVE")
            and index.partition.name in fixed
        ):
            return index.name, index.keys
    return None


def plan(facts: TableFacts, *, filters: list[Filter], sort: list[Sort]) -> Plan:
    columns, tags = columns_of(facts)
    known = {column.name: column for column in columns}
    for used in [one.column for one in filters] + [one.column for one in sort]:
        if used not in known:
            raise ValueError(say('Relation has no column "{column}"', column=used))
    for one in filters:
        if one.op not in known[one.column].filter_operators:
            raise ValueError(say('Cannot filter column "{name}" with "{op}"', name=one.column, op=one.op))
    places = Placeholders()
    params: dict[str, Any] = {"TableName": facts.name}
    chosen = _key_set(facts, filters)
    if chosen is None:
        if sort:
            raise ValueError(
                say(
                    'DynamoDB sorts only by the sort key; filter the partition key "{name}" with = first',
                    name=facts.partition.name,
                )
            )
        filter_text = joined([condition(one, tags[one.column], places) for one in filters])
        if filter_text:
            params["FilterExpression"] = filter_text
        return Plan("scan", params | places.params(), columns, tags, None)
    index, keys = chosen
    partition, sort_key = keys[0], (keys[1] if len(keys) > 1 else None)
    on_partition = [one for one in filters if one.column == partition.name]
    on_sort = [one for one in filters if sort_key is not None and one.column == sort_key.name]
    if len(on_partition) != 1:
        raise ValueError(say('Filter the partition key "{name}" once, with =', name=partition.name))
    for order in sort:
        if sort_key is None or order.column != sort_key.name:
            raise ValueError(say('Only the sort key of this read can be sorted by'))
    for one in on_sort:
        if not isinstance(one, ScalarFilter) or one.op not in _KEY_OPS:
            raise ValueError(
                say('The sort key "{name}" takes =, <, <=, >, >= or begins with', name=one.column)
            )
    parts = [condition(on_partition[0], partition.tag, places)]
    if on_sort and sort_key is not None:
        parts.append(key_condition([one for one in on_sort if isinstance(one, ScalarFilter)], sort_key.tag, places))
    params["KeyConditionExpression"] = joined(parts)
    rest = [one for one in filters if one not in on_partition and one not in on_sort]
    filter_text = joined([condition(one, tags[one.column], places) for one in rest])
    if filter_text:
        params["FilterExpression"] = filter_text
    if index is not None:
        params["IndexName"] = index
    if sort and sort[0].descending:
        params["ScanIndexForward"] = False
    return Plan("query", params | places.params(), columns, tags, index)


def with_page_fields(columns: list[FetchColumn], items: Sequence[Mapping[str, Any]]) -> list[FetchColumn]:
    """The sampled columns, then any attribute met only on this page: shown,
    and offered for nothing until a sample meets it (D512)."""
    known = {column.name for column in columns}
    extra: dict[str, Tag | None] = {}
    for item in items:
        for name, value in item.items():
            if name not in known:
                tag = tag_of(value)
                extra[name] = extra.get(name) or (None if tag == "NULL" else tag)
    return columns + [FetchColumn(name=name, type=column_type(tag), nullable=True) for name, tag in extra.items()]


@dataclass
class Spent:
    """What the requests behind one page read and billed."""

    calls: int = 0
    scanned: int = 0
    units: Decimal = Decimal(0)


def _token(answer: Mapping[str, Any]) -> str:
    last = answer.get("LastEvaluatedKey")
    if not last:
        return ""
    return json.dumps({name: typed_json(value) for name, value in last.items()}, sort_keys=True)


def start_key(token: str) -> dict[str, Any]:
    loaded = json.loads(token)
    return {str(name): from_typed_json(value) for name, value in loaded.items()}


async def read_items(
    call: Any, tokens: Tokens, prepared: Plan, offset: int, size: int, spent: Spent
) -> tuple[list[dict[str, Any]], bool]:
    """The items of the page at `offset`, and whether more follow."""
    if offset + size > DEPTH_CEILING:
        raise ValueError(
            say("Pages reach {count} items deep; filter by the key instead", count=DEPTH_CEILING)
        )

    async def page(asked: int, token: str) -> tuple[list[dict[str, Any]], str]:
        spent.calls += 1
        if spent.calls > CALLS_AT_MOST:
            raise ValueError(say("Too few items match for one page; filter by the key instead"))
        body = {**prepared.params, "Limit": asked, "ReturnConsumedCapacity": "TOTAL"}
        if token:
            body["ExclusiveStartKey"] = start_key(token)
        answer = await call(prepared.operation, body)
        spent.scanned += int(answer.get("ScannedCount") or 0)
        units = (answer.get("ConsumedCapacity") or {}).get("CapacityUnits")
        if isinstance(units, int | float | Decimal):
            spent.units += Decimal(str(units))
        return [dict(one) for one in answer.get("Items") or []], _token(answer)

    return await walk(tokens, prepared.question(), offset, size, page)


def cost_note(prepared: Plan, facts: TableFacts, spent: Spent, shown: int) -> PageCost:
    units = f"{spent.units.normalize():f}"
    if prepared.operation == "scan":
        note = say(
            'A Scan read {scanned} items for {shown} shown and used {units} read capacity units; '
            'filter the partition key "{name}" with = to Query instead',
            scanned=spent.scanned,
            shown=shown,
            units=units,
            name=facts.partition.name,
        )
    elif prepared.index is not None:
        note = say(
            "Queried by the index {index}: {units} read capacity units", index=prepared.index, units=units
        )
    else:
        note = say("Queried by the key: {units} read capacity units", units=units)
    return PageCost(bytes=0, note=note)


def rows_of(columns: list[FetchColumn], items: Sequence[Mapping[str, Any]]) -> list[list[str | None]]:
    return [[read_cell(item.get(column.name)) for column in columns] for item in items]


def page_result(
    facts: TableFacts,
    prepared: Plan,
    items: list[dict[str, Any]],
    has_more: bool,
    spent: Spent,
    *,
    editing: str | None,
) -> FetchResult:
    columns = [
        column.model_copy(
            update={
                "editable": editing is None and column.name not in facts.key_names,
                "insertable": editing is None,
            }
        )
        for column in prepared.columns
    ]
    columns = with_page_fields(columns, items)
    return FetchResult(
        columns=columns,
        rows=rows_of(columns, items),
        has_more=has_more,
        row_handles=[handle_of(facts, item) for item in items],
        update_supported=editing is None,
        update_reason=editing,
        insert_supported=editing is None,
        insert_reason=editing,
        delete_supported=editing is None,
        delete_reason=editing,
        cost=cost_note(prepared, facts, spent, len(items)),
    )


class DynamodbFetch:
    def __init__(self, session: DynamodbSession, relation: DynamodbRelation) -> None:
        self._session = session
        self._relation = relation
        # Shared by a page of rows and a page of documents of the same read.
        self.tokens = Tokens()

    async def plan(self, node_id: str, filters: list[Filter], sort: list[Sort]) -> tuple[TableFacts, Plan]:
        facts = await self._relation.facts(node_id)
        return facts, plan(facts, filters=filters, sort=sort)

    async def fetch(self, request: FetchRequest) -> FetchResult:
        facts, prepared = await self.plan(request.node_id, request.filters, request.sort)
        spent = Spent()
        items, has_more = await read_items(
            self._session.call, self.tokens, prepared, request.offset, request.limit, spent
        )
        return page_result(facts, prepared, items, has_more, spent, editing=None)
