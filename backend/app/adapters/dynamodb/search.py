"""Finding tables and reports by name, and every item of a read exported (D517).

Search lists the region's table names, which bills nothing, and classes them
by the shared word rule. Tables are not found by their attributes: those are
read from a sample of items, and reading every table's would bill each one.

An export walks a read to its end, Query or Scan as a page would, with no
depth ceiling: the person asked for every item. It bills like the page does.
"""

from collections.abc import AsyncIterator
from typing import Any

from app.adapters.dynamodb.catalog import report_node, table_node
from app.adapters.dynamodb.fetch import DynamodbFetch
from app.adapters.dynamodb.reports import (
    REPORTS,
    SECTION_ID,
    SECTION_TITLE,
    in_section,
    is_section,
    report_for,
)
from app.adapters.dynamodb.session import DynamodbSession
from app.adapters.dynamodb.tables import DynamodbTables
from app.adapters.dynamodb.values import read_cell
from app.adapters.export import EXPORT_BATCH_SIZE, ExportBatch, ExportRequest
from app.adapters.listed import listed_page
from app.adapters.search import (
    Kept,
    KeptName,
    NameBatch,
    NodeMatch,
    NodeSearchRequest,
    NodeSearchResult,
    SearchBounds,
    class_of_name,
    class_rank,
    words_of,
)
from app.core.translation import say

OWN_SECONDS = 5.0


class DynamodbSearch:
    def __init__(self, tables: DynamodbTables) -> None:
        self._tables = tables

    async def search_nodes(self, request: NodeSearchRequest, bounds: SearchBounds | None = None) -> NodeSearchResult:
        words = words_of(request.query)
        if not words:
            raise ValueError(say("A search needs something to look for"))
        if request.node_id is not None and is_section(request.node_id):
            return _reports(words, request.limit)
        if request.node_id is not None:
            raise ValueError(say("A search starts at the top or among the reports"))
        names = await self._tables.names()
        kept: Kept[NodeMatch] = Kept(request.limit)
        for name in names:
            match_class = class_of_name(words, name)
            if match_class is not None and kept.wants(match_class):
                kept.add(match_class, NodeMatch(node=table_node(name), parent_id=None, location=""))
        complete = not kept.dropped
        return NodeSearchResult(
            matches=kept.items(),
            complete=complete,
            notice=None if complete else say("The first {limit} matches; there may be more", limit=request.limit),
            extent=len(names),
        )

    async def enumerate_names(self, limit: int, bounds: SearchBounds) -> AsyncIterator[NameBatch]:
        names = await self._tables.names()
        notice = (
            say("More than {limit} names; the first {limit} are kept", limit=f"{limit:,}") if len(names) > limit else None
        )
        yield NameBatch(names=[KeptName(node=table_node(name), parent_id=None, location="") for name in names[:limit]], notice=notice)


def _reports(words: tuple[str, ...], limit: int) -> NodeSearchResult:
    found = [
        (class_rank(match_class), title, report)
        for report in REPORTS
        if (match_class := class_of_name(words, title := say(report.title))) is not None
    ]
    found.sort(key=lambda one: (one[0], one[1]))
    return NodeSearchResult(
        matches=[
            NodeMatch(node=report_node(report), parent_id=SECTION_ID, location=say(SECTION_TITLE))
            for _, _, report in found[:limit]
        ],
        complete=len(found) <= limit,
    )


class DynamodbExport:
    def __init__(self, session: DynamodbSession, tables: DynamodbTables, fetch: DynamodbFetch) -> None:
        self._session = session
        self._tables = tables
        self._fetch = fetch

    def export_rows(self, request: ExportRequest) -> AsyncIterator[ExportBatch]:
        return self._stream(request)

    async def _stream(self, request: ExportRequest) -> AsyncIterator[ExportBatch]:
        report = report_for(request.node_id)
        if report is not None:
            columns = list(report.columns)
            names = [column.name for column in columns]
            unknown = [name for name in request.columns if name not in names]
            if unknown:
                raise ValueError(say('Unknown export column: "{column}"', column=unknown[0]))
            rows = listed_page(columns, await report.read(self._session, self._tables), request.filters, request.sort)
            picked = [names.index(name) for name in request.columns]
            for at_row in range(0, len(rows), EXPORT_BATCH_SIZE):
                yield ExportBatch(rows=[[row[at] for at in picked] for row in rows[at_row : at_row + EXPORT_BATCH_SIZE]])
            return
        if in_section(request.node_id):
            raise ValueError(say('"{node_id}" is not a report of this source', node_id=request.node_id))
        # A column is any attribute: an item lacking it gives an empty cell,
        # and a name is never part of a request, only read out of items.
        _, prepared = await self._fetch.plan(request.node_id, request.filters, request.sort)
        start: dict[str, Any] | None = None
        batch: list[list[str | None]] = []
        while True:
            body = {**prepared.params} | ({"ExclusiveStartKey": start} if start else {})
            answer = await self._session.call(prepared.operation, body)
            for item in answer.get("Items") or []:
                batch.append([read_cell(item.get(name)) for name in request.columns])
                if len(batch) == EXPORT_BATCH_SIZE:
                    yield ExportBatch(rows=batch)
                    batch = []
            start = answer.get("LastEvaluatedKey") or None
            if start is None:
                break
        if batch:
            yield ExportBatch(rows=batch)
