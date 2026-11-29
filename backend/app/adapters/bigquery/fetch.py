"""Reading a page of a BigQuery table (D482).

A table's or a snapshot's page with no filter and no order is
`tabledata.list`, which costs nothing. Anything else is a query: columns
checked against `tables.get` and quoted with backticks, values as named
parameters, and the cost guard first (D484).
"""

from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any, assert_never

from app.adapters.bigquery.cost import (
    EXPORT_ASK,
    EXPORT_QUESTION,
    billed,
    cost_text,
    judge,
)
from app.adapters.bigquery.edits import edit_refusal, editable_field, handle_of, key_of
from app.adapters.bigquery.paid import PaidReports, allowed, paid_page, paid_report_for
from app.adapters.bigquery.relation import CHANGEABLE, BigqueryRelation, TableFacts
from app.adapters.bigquery.reports import exported, in_section, page, read_report
from app.adapters.bigquery.session import BigquerySession
from app.adapters.bigquery.types import (
    cells,
    column_facts,
    column_type,
    parameter_of,
    quoted,
)
from app.adapters.export import (
    EXPORT_BATCH_SIZE,
    ExportBatch,
    ExportCostQuestion,
    ExportRequest,
)
from app.adapters.fetch import (
    PAGE_COMMANDS,
    FetchColumn,
    FetchRequest,
    FetchResult,
    Filter,
    InFilter,
    NullFilter,
    PageCost,
    ScalarFilter,
)
from app.adapters.protocol import AdapterError
from app.core.translation import say

_COMPARISONS = {"eq": "=", "ne": "!=", "gt": ">", "gte": ">=", "lt": "<", "lte": "<="}


@dataclass(frozen=True)
class PreparedRead:
    facts: TableFacts
    columns: list[FetchColumn]
    request: FetchRequest

    @property
    def free(self) -> bool:
        """Whether `tabledata.list` can serve it."""
        return self.facts.listable and not self.request.filters and not self.request.sort

    def statement(self) -> tuple[str, dict[str, tuple[str, str]]]:
        """SELECT, WHERE and ORDER BY, without a page."""
        params: dict[str, tuple[str, str]] = {}
        fields = {str(field.get("name")): field for field in self.facts.fields}
        conditions = [_condition(filter_, fields, self.columns, params) for filter_ in self.request.filters]
        # Names are the table's own columns from `tables.get`, quoted; values are parameters.
        selected = ", ".join(quoted(column.name) for column in self.columns)
        text = f"SELECT {selected} FROM {self.facts.path}"  # noqa: S608
        if conditions:
            text += " WHERE " + " AND ".join(conditions)
        if self.request.sort:
            text += " ORDER BY " + ", ".join(
                f"{quoted(item.column)} {'DESC' if item.descending else 'ASC'}" for item in self.request.sort
            )
        return text, params


def columns_of(facts: TableFacts, *, edited: bool = False) -> list[FetchColumn]:
    # Rows arrive in a table by load jobs (D488), never from the grid.
    loaded = facts.type in CHANGEABLE
    columns = []
    for field in facts.fields:
        found = column_facts(field)
        columns.append(
            FetchColumn(
                name=str(field.get("name")),
                type=column_type(field),
                sortable=found.sortable,
                filter_operators=found.operators,
                nullable=str(field.get("mode") or "NULLABLE").upper() == "NULLABLE",
                insertable=loaded,
                # Where rows are edited in the grid (D491), a key names the row
                # and is not itself changed there.
                editable=edited and editable_field(field) and str(field.get("name")) not in key_of(facts),
            )
        )
    return columns


def _condition(
    filter_: Filter,
    fields: dict[str, dict[str, Any]],
    columns: list[FetchColumn],
    params: dict[str, tuple[str, str]],
) -> str:
    column = next(one for one in columns if one.name == filter_.column)
    if filter_.op not in column.filter_operators:
        raise ValueError(say('Cannot filter column "{name}" with "{op}"', name=column.name, op=filter_.op))
    field = fields[column.name]
    name = quoted(column.name)

    def parameter(value: str) -> str:
        try:
            typed = parameter_of(field, value)
        except ValueError:
            raise ValueError(say('Invalid value for column "{name}"', name=column.name)) from None
        key = f"p{len(params)}"
        params[key] = typed
        return f"@{key}"

    match filter_:
        case NullFilter(op=op):
            return f"{name} IS NULL" if op == "is_null" else f"{name} IS NOT NULL"
        case InFilter(values=values):
            return f"{name} IN ({', '.join(parameter(value) for value in values)})"
        case ScalarFilter(op="contains", value=value):
            # A function rather than LIKE, so that `%` and `_` are characters.
            return f"STRPOS({name}, {parameter(value)}) > 0"
        case ScalarFilter(op="starts_with", value=value):
            return f"STARTS_WITH({name}, {parameter(value)})"
        case ScalarFilter(op=op, value=value):
            return f"{name} {_COMPARISONS[op]} {parameter(value)}"
        case unreachable:
            assert_never(unreachable)


class BigqueryFetch:
    def __init__(self, session: BigquerySession, relation: BigqueryRelation) -> None:
        self._session = session
        self._relation = relation
        self._paid = PaidReports(session)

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
        # Every filter is checked once here, before anything is asked of Google.
        prepared.statement()
        return prepared

    async def fetch(self, request: FetchRequest) -> FetchResult:
        if in_section(request.node_id):
            paid = paid_report_for(request.node_id)
            if paid is not None and allowed(self._session):
                rows, cost = await self._paid.read(paid, request)
                return paid_page(paid, request, rows, cost)
            return page(request, await read_report(self._session, request.node_id))
        prepared = await self.prepare(request)
        if prepared.free:
            return await self._listed(prepared)
        return await self._queried(prepared)

    def export_rows(self, request: ExportRequest) -> AsyncIterator[ExportBatch]:
        return self._export(request)

    async def _export(self, request: ExportRequest) -> AsyncIterator[ExportBatch]:
        """Every row: free pages when the grid has no filter or order (D487).

        Otherwise the grid's query, through the guard; a download cannot stop to
        ask, so above the question threshold it is refused.
        """
        if in_section(request.node_id):
            paid = paid_report_for(request.node_id)
            if paid is not None and allowed(self._session):
                listed = await self._paid.export(paid, request)
            else:
                listed = await read_report(self._session, request.node_id)
            rows = exported(listed, request)
            for start in range(0, len(rows), EXPORT_BATCH_SIZE):
                yield ExportBatch(rows=rows[start : start + EXPORT_BATCH_SIZE])
            return
        prepared = await self.prepare(
            FetchRequest(node_id=request.node_id, limit=1, filters=request.filters, sort=request.sort)
        )
        facts = prepared.facts
        known = {str(field.get("name")) for field in facts.fields}
        unknown = [name for name in request.columns if name not in known]
        if unknown:
            raise ValueError(say('Unknown export column: "{column}"', column=unknown[0]))
        if prepared.free:
            order = [next(i for i, f in enumerate(facts.fields) if f.get("name") == name) for name in request.columns]
            async for found in self._session.table_pages(
                facts.project, facts.dataset, facts.name, size=EXPORT_BATCH_SIZE
            ):
                for start in range(0, len(found), EXPORT_BATCH_SIZE):
                    batch = [cells(facts.fields, row) for row in found[start : start + EXPORT_BATCH_SIZE]]
                    yield ExportBatch(rows=[[row[index] for index in order] for row in batch])
            return
        self._partition_checked(prepared)
        text, params = prepared.statement()
        estimate = await self._session.estimate(text, params, facts.location)
        paying = allowed(self._session)
        judged = judge(
            self._session.options,
            billed(estimate.bytes_processed, 1),
            request.spend_bytes if paying else None,
            EXPORT_ASK if paying else EXPORT_QUESTION,
        )
        if judged.question is not None:
            # Free, a download cannot be asked about and is refused; with paid
            # queries allowed, it asks first (D490).
            if paying:
                raise ExportCostQuestion(judged.question, judged.bytes_billed)
            raise ValueError(judged.question)
        async for schema, found in self._session.query_pages(
            text, params, size=EXPORT_BATCH_SIZE, location=facts.location
        ):
            fields = schema or facts.fields
            names = [str(field.get("name")) for field in fields]
            order = [names.index(name) for name in request.columns]
            for start in range(0, len(found), EXPORT_BATCH_SIZE):
                batch = [cells(fields, row) for row in found[start : start + EXPORT_BATCH_SIZE]]
                yield ExportBatch(rows=[[row[index] for index in order] for row in batch])

    @staticmethod
    def _partition_checked(prepared: PreparedRead) -> None:
        facts, request = prepared.facts, prepared.request
        column = facts.partition_column
        if facts.requires_partition_filter and column and column not in {one.column for one in request.filters}:
            # Google refuses it, even as a dry run (checked).
            raise AdapterError(
                "config", say('This table is read only with a filter on "{column}", its partitioning column', column=column)
            )

    def _page(self, prepared: PreparedRead, rows: list[list[str | None]], more: bool, cost: PageCost | None) -> FetchResult:
        refused = edit_refusal(self._session, prepared.facts)
        if refused is None:
            # Paid queries allowed and a key declared: the grid edits rows (D491).
            columns = columns_of(prepared.facts, edited=True)
            return FetchResult(
                columns=[column.model_copy(update={"insertable": True}) for column in columns],
                rows=rows,
                has_more=more,
                row_handles=[handle_of(prepared.facts, row) for row in rows],
                update_supported=True,
                insert_supported=True,
                delete_supported=True,
                page_commands=list(PAGE_COMMANDS),
                cost=cost,
            )
        return FetchResult(
            columns=prepared.columns,
            rows=rows,
            has_more=more,
            update_reason=refused,
            insert_reason=refused,
            delete_reason=refused,
            page_commands=list(PAGE_COMMANDS),
            cost=cost,
        )

    async def _listed(self, prepared: PreparedRead) -> FetchResult:
        facts, request = prepared.facts, prepared.request
        found, total = await self._session.table_rows(
            facts.project, facts.dataset, facts.name, start=request.offset, count=request.limit + 1, fields=[]
        )
        rows = [cells(facts.fields, row) for row in found[: request.limit]]
        more = len(found) > request.limit or (total is not None and request.offset + len(rows) < total)
        return self._page(prepared, rows, more, None)

    async def _queried(self, prepared: PreparedRead) -> FetchResult:
        facts, request = prepared.facts, prepared.request
        self._partition_checked(prepared)
        text, params = prepared.statement()
        text += f" LIMIT {request.limit + 1} OFFSET {request.offset}"
        location = str(facts.body.get("location") or "") or None
        estimate = await self._session.estimate(text, params, location)
        judged = judge(self._session.options, billed(estimate.bytes_processed, 1), request.spend_bytes)
        if judged.question is not None:
            return self._page(prepared, [], False, PageCost(bytes=judged.bytes_billed, question=judged.question))
        answer = await self._session.query(text, params, rows=request.limit + 1, location=location)
        schema = answer.schema or facts.fields
        rows = [cells(schema, row) for row in answer.rows[: request.limit]]
        note = (
            say("Read by a query; BigQuery answered from its cache, at no cost")
            if answer.cache_hit
            else say("Read by a query that billed {cost}", cost=cost_text(self._session.options, answer.bytes_billed))
        )
        return self._page(prepared, rows, len(answer.rows) > request.limit, PageCost(bytes=answer.bytes_billed, note=note))
