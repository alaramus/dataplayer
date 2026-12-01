"""Reading a page of a Spanner table (D529).

One `executeSql` in a strong read-only transaction: the columns checked
against `INFORMATION_SCHEMA` and quoted in the database's dialect, the
filters as typed parameters, the reader's sort and then the primary key, which
makes the order total, `LIMIT n+1 OFFSET m`.
"""

from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import assert_never

from app.adapters.export import EXPORT_BATCH_SIZE, ExportBatch, ExportRequest
from app.adapters.fetch import (
    PAGE_COMMANDS,
    FetchColumn,
    FetchRequest,
    FetchResult,
    Filter,
    InFilter,
    NullFilter,
    ScalarFilter,
)
from app.adapters.spanner.edits import edit_refusal, handle_of, shaped_columns
from app.adapters.spanner.ids import table_id
from app.adapters.spanner.inspection import ColumnFacts, TableFacts
from app.adapters.spanner.references import fetch_references
from app.adapters.spanner.relation import SpannerRelation
from app.adapters.spanner.reports import exported, in_section, page, read_report
from app.adapters.spanner.session import SpannerSession
from app.adapters.spanner.shape import columns_of, read_columns
from app.adapters.spanner.sql import (
    SQL,
    Composable,
    Composed,
    Identifier,
    Params,
    Table,
)
from app.adapters.spanner.types import cells, value_of
from app.core.translation import say

_COMPARISONS = {"eq": "=", "ne": "!=", "gt": ">", "gte": ">=", "lt": "<", "lte": "<="}


@dataclass(frozen=True)
class PreparedRead:
    facts: TableFacts
    columns: list[FetchColumn]
    request: FetchRequest

    def statement(self, params: Params) -> Composed:
        """SELECT, WHERE and ORDER BY, without a page."""
        dialect = self.facts.dialect
        known = {column.name: column for column in read_columns(self.facts)}
        conditions = [_condition(filter_, self.columns, known, params) for filter_ in self.request.filters]
        statement = SQL("SELECT {} FROM {}").format(
            SQL(", ").join(Identifier(dialect, column.name) for column in self.columns),
            Table(dialect, self.facts.schema, self.facts.name),
        )
        if conditions:
            statement += SQL(" WHERE ") + SQL(" AND ").join(conditions)
        sorted_by = [item.column for item in self.request.sort]
        ordering: list[Composable] = [
            SQL("{} DESC" if item.descending else "{} ASC").format(Identifier(dialect, item.column))
            for item in self.request.sort
        ]
        ordering += [
            SQL("{} ASC").format(Identifier(dialect, name)) for name in self.facts.key if name not in sorted_by
        ]
        if ordering:
            statement += SQL(" ORDER BY ") + SQL(", ").join(ordering)
        return statement


def _condition(
    filter_: Filter, columns: list[FetchColumn], known: dict[str, ColumnFacts], params: Params
) -> Composable:
    column = next(one for one in columns if one.name == filter_.column)
    if filter_.op not in column.filter_operators:
        raise ValueError(say('Cannot filter column "{name}" with "{op}"', name=column.name, op=filter_.op))
    facts = known[column.name]
    name = Identifier(params.dialect, column.name)

    def parameter(value: str) -> Composable:
        try:
            typed = value_of(facts.type, value)
        except ValueError:
            raise ValueError(say('Invalid value for column "{name}"', name=column.name)) from None
        return params.add(typed, facts.type.json)

    def text(value: str) -> Composable:
        return params.add(value, {"code": "STRING"})

    match filter_:
        case NullFilter(op=op):
            return SQL("{} IS NULL" if op == "is_null" else "{} IS NOT NULL").format(name)
        case InFilter(values=values):
            return SQL("{} IN ({})").format(name, SQL(", ").join(parameter(value) for value in values))
        case ScalarFilter(op="contains", value=value):
            # A function rather than LIKE, so that `%` and `_` are characters.
            return SQL("STRPOS({}, {}) > 0").format(name, text(value))
        case ScalarFilter(op="starts_with", value=value):
            return SQL("STARTS_WITH({}, {})").format(name, text(value))
        case ScalarFilter(op=op, value=value):
            return SQL("{} " + _COMPARISONS[op] + " {}").format(name, parameter(value))
        case unreachable:
            assert_never(unreachable)


class SpannerFetch:
    def __init__(self, session: SpannerSession, relation: SpannerRelation) -> None:
        self._session = session
        self._relation = relation

    async def prepare(self, request: FetchRequest) -> PreparedRead:
        facts = await self._relation.facts(request.node_id)
        prepared = PreparedRead(facts=facts, columns=columns_of(facts), request=request)
        known = {column.name: column for column in prepared.columns}
        for used in [item.column for item in request.filters] + [item.column for item in request.sort]:
            if used not in known:
                raise ValueError(say('Relation has no column "{column}"', column=used))
        for sort in request.sort:
            if not known[sort.column].sortable:
                raise ValueError(say('Cannot sort column "{column}"', column=sort.column))
        # Every filter is checked once here, so a bad one is refused before Spanner is asked.
        prepared.statement(Params(facts.dialect))
        return prepared

    async def fetch(self, request: FetchRequest) -> FetchResult:
        if in_section(request.node_id):
            return page(request, await read_report(self._session, request.node_id))
        prepared = await self.prepare(request)
        facts = prepared.facts
        params = Params(facts.dialect)
        statement = prepared.statement(params)
        statement += SQL(" LIMIT {} OFFSET {}").format(
            params.add(str(request.limit + 1), {"code": "INT64"}),
            params.add(str(request.offset), {"code": "INT64"}),
        )
        answer = await self._session.query(facts.instance, facts.database, statement.text(), params.values)
        rows = [cells(answer.fields, row) for row in answer.rows[: request.limit]]
        refused = edit_refusal(facts)
        parent_key = await self._parent_key(facts)
        return FetchResult(
            columns=shaped_columns(facts),
            rows=rows,
            has_more=len(answer.rows) > request.limit,
            row_handles=[handle_of(facts, row) for row in rows],
            references=fetch_references(facts, parent_key),
            update_supported=refused is None,
            update_reason=refused,
            insert_supported=refused is None,
            insert_reason=refused,
            delete_supported=refused is None,
            delete_reason=refused,
            page_commands=list(PAGE_COMMANDS),
        )

    async def _parent_key(self, facts: TableFacts) -> list[str] | None:
        if facts.row.parent is None:
            return None
        parent = await self._relation.facts(table_id(facts.instance, facts.database, facts.schema, facts.row.parent))
        return list(parent.key)

    def export_rows(self, request: ExportRequest) -> AsyncIterator[ExportBatch]:
        return self._export(request)

    async def _export(self, request: ExportRequest) -> AsyncIterator[ExportBatch]:
        """Every row the grid's filters and order select, a page at a time."""
        if in_section(request.node_id):
            rows = exported(await read_report(self._session, request.node_id), request)
            for start in range(0, len(rows), EXPORT_BATCH_SIZE):
                yield ExportBatch(rows=rows[start : start + EXPORT_BATCH_SIZE])
            return
        prepared = await self.prepare(
            FetchRequest(node_id=request.node_id, filters=request.filters, sort=request.sort, limit=1)
        )
        known = {column.name: column for column in prepared.columns}
        for name in request.columns:
            if name not in known:
                raise ValueError(say('Relation has no column "{column}"', column=name))
        prepared = PreparedRead(
            facts=prepared.facts, columns=[known[name] for name in request.columns], request=prepared.request
        )
        facts = prepared.facts
        offset = 0
        while True:
            params = Params(facts.dialect)
            statement = prepared.statement(params)
            statement += SQL(" LIMIT {} OFFSET {}").format(
                params.add(str(EXPORT_BATCH_SIZE), {"code": "INT64"}),
                params.add(str(offset), {"code": "INT64"}),
            )
            answer = await self._session.query(facts.instance, facts.database, statement.text(), params.values)
            rows = [cells(answer.fields, row) for row in answer.rows]
            if rows:
                yield ExportBatch(rows=rows)
            if len(rows) < EXPORT_BATCH_SIZE:
                return
            offset += len(rows)

