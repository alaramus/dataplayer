"""Finding datasets and tables by name, and tables by their columns (D202, D487).

BigQuery has no free search: a name is found by walking `datasets.list` and
`tables.list`, which cost nothing, under the walk's bounds; `INFORMATION_SCHEMA`
would bill every search. The shared word rule (`class_of_name`) classes what
the walk meets and keeps the best. A search by column reads only the tables
described this session, never every table.
"""

import asyncio
from collections.abc import AsyncIterator
from typing import Any

from app.adapters.bigquery.catalog import dataset_node, relation_node
from app.adapters.bigquery.ids import dataset_id, named, project_id
from app.adapters.bigquery.paid import allowed, columns_matching
from app.adapters.bigquery.relation import BigqueryRelation, TableFacts
from app.adapters.bigquery.reports import (
    REPORTS,
    SECTION_ID,
    SECTION_TITLE,
    in_section,
    is_section,
    report_node,
)
from app.adapters.bigquery.session import BigquerySession, Gone
from app.adapters.protocol import AdapterError, NodeNotFound
from app.adapters.search import (
    MAX_EXCERPT_CHARACTERS,
    Kept,
    KeptName,
    NameBatch,
    NodeMatch,
    NodeSearchRequest,
    NodeSearchResult,
    SearchBounds,
    class_of_name,
    class_rank,
    out_of_time,
    words_of,
)
from app.core.translation import say

# What a search is given when its caller gives it no clock: each dataset is a call.
OWN_SECONDS = 10.0
# Datasets whose tables are listed at once.
AT_ONCE = 8
_BATCH = 1000


def _words(request: NodeSearchRequest) -> tuple[str, ...]:
    words = words_of(request.query)
    if not words:
        raise ValueError(say("A search needs something to look for"))
    return words


def _place(node_id: str | None) -> tuple[str | None, str | None]:
    """The project and the dataset a search starts in; a refusal below them."""
    if node_id is None:
        return None, None
    where = named(node_id)
    if where.table is not None or where.folder is not None:
        raise ValueError(say("A search starts at the top, in a project, in a dataset or among the reports"))
    return where.project, where.dataset


class BigquerySearch:
    def __init__(self, session: BigquerySession, relation: BigqueryRelation) -> None:
        self._session = session
        self._relation = relation

    async def _scope(self, node_id: str | None) -> list[tuple[str, str | None]]:
        project, dataset = _place(node_id)
        projects = await self._session.projects()
        if project is None:
            return [(one, None) for one in projects]
        if project not in projects:
            raise NodeNotFound(node_id or "")
        if dataset is not None and await self._session.dataset(project, dataset) is None:
            raise NodeNotFound(node_id or "")
        return [(project, dataset)]

    async def search_nodes(self, request: NodeSearchRequest, bounds: SearchBounds | None = None) -> NodeSearchResult:
        words = _words(request)
        if request.node_id is not None and is_section(request.node_id):
            return _reports(words, request.limit)
        if request.node_id is not None and in_section(request.node_id):
            raise ValueError(say("A search starts at the top, in a project, in a dataset or among the reports"))
        clock = bounds or SearchBounds.within(OWN_SECONDS)
        kept: Kept[NodeMatch] = Kept(request.limit)
        looked = 0
        stopped = False
        for project, only in await self._scope(request.node_id):
            if only is None:
                try:
                    datasets = await self._session.datasets(project)
                except (AdapterError, Gone):
                    continue
                names = [str((item.get("datasetReference") or {}).get("datasetId") or "") for item in datasets.items]
            else:
                names = [only]
            for start in range(0, len(names), AT_ONCE):
                if clock.over():
                    stopped = True
                    break
                chunk = names[start : start + AT_ONCE]
                listings = await asyncio.gather(*(self._tables(project, dataset) for dataset in chunk))
                for dataset, items in zip(chunk, listings, strict=True):
                    looked += 1 + len(items)
                    if only is None and (found := class_of_name(words, dataset)) is not None and kept.wants(found):
                        kept.add(
                            found,
                            NodeMatch(node=dataset_node(project, dataset), parent_id=project_id(project), location=project),
                        )
                    for item in items:
                        name = str((item.get("tableReference") or {}).get("tableId") or "")
                        if (found := class_of_name(words, name)) is not None and kept.wants(found):
                            kept.add(
                                found,
                                NodeMatch(
                                    node=relation_node(project, dataset, item),
                                    parent_id=dataset_id(project, dataset),
                                    location=f"{project}.{dataset}",
                                ),
                            )
            if stopped:
                break
        complete = not kept.dropped and not stopped
        notice = None
        if stopped:
            notice = out_of_time(looked, "entries")
        elif kept.dropped:
            notice = say("The first {limit} matches; there may be more", limit=request.limit)
        return NodeSearchResult(matches=kept.items(), complete=complete, notice=notice)

    async def _tables(self, project: str, dataset: str) -> list[dict[str, Any]]:
        """A dataset's tables, or none when Google refuses them."""
        try:
            return (await self._session.tables(project, dataset)).items
        except (AdapterError, Gone):
            return []

    async def search_columns(
        self, request: NodeSearchRequest, bounds: SearchBounds | None = None
    ) -> NodeSearchResult:
        """Tables by a column's name or description, among those described this session."""
        words = _words(request)
        if request.node_id is not None and in_section(request.node_id):
            return NodeSearchResult()
        project, dataset = _place(request.node_id)
        if allowed(self._session):
            everywhere = await columns_matching(self._session, words)
            if everywhere is not None:
                return _columns_found(everywhere, words, project, dataset, request.limit)
        best: list[tuple[int, str, TableFacts]] = []
        for facts in self._relation.described():
            if (project is not None and facts.project != project) or (dataset is not None and facts.dataset != dataset):
                continue
            found: tuple[int, str] | None = None
            for field in facts.fields:
                column = str(field.get("name"))
                described = str(field.get("description") or "")
                if (match := class_of_name(words, column)) is not None:
                    candidate = (class_rank(match), column)
                elif described and class_of_name(words, described) is not None:
                    candidate = (4, f"{column}: {described}")
                else:
                    continue
                if found is None or candidate[0] < found[0]:
                    found = candidate
            if found is not None:
                best.append((found[0], found[1][:MAX_EXCERPT_CHARACTERS], facts))
        best.sort(key=lambda one: (one[0], one[2].name, one[2].dataset))
        matches = [
            NodeMatch(
                node=relation_node(facts.project, facts.dataset, facts.body),
                parent_id=dataset_id(facts.project, facts.dataset),
                location=f"{facts.project}.{facts.dataset}",
                excerpt=evidence,
            )
            for _, evidence, facts in best[: request.limit]
        ]
        return NodeSearchResult(
            matches=matches,
            complete=len(best) <= request.limit,
            notice=say("Only the tables opened since the connection was made are searched by their columns"),
        )

    async def enumerate_names(self, limit: int, bounds: SearchBounds) -> AsyncIterator[NameBatch]:
        """Every dataset and table of the shown projects, for a kept list (D213)."""
        count = 0
        names: list[KeptName] = []
        for project in await self._session.projects():
            try:
                datasets = await self._session.datasets(project)
            except (AdapterError, Gone):
                yield NameBatch(unread=[project_id(project)])
                continue
            for item in datasets.items:
                dataset = str((item.get("datasetReference") or {}).get("datasetId") or "")
                if bounds.over() or count >= limit:
                    yield NameBatch(
                        names=names,
                        notice=(
                            say("Time ran out before every dataset was read")
                            if count < limit
                            else say("More than {limit} names; the first {limit} are kept", limit=f"{limit:,}")
                        ),
                    )
                    return
                names.append(KeptName(node=dataset_node(project, dataset), parent_id=project_id(project), location=project))
                count += 1
                try:
                    tables = await self._session.tables(project, dataset)
                except (AdapterError, Gone):
                    yield NameBatch(names=names, unread=[dataset_id(project, dataset)])
                    names = []
                    continue
                for table in tables.items[: max(0, limit - count)]:
                    names.append(
                        KeptName(
                            node=relation_node(project, dataset, table),
                            parent_id=dataset_id(project, dataset),
                            location=f"{project}.{dataset}",
                        )
                    )
                    count += 1
                if len(names) >= _BATCH:
                    yield NameBatch(names=names)
                    names = []
        if names:
            yield NameBatch(names=names)


def _columns_found(
    found: list[tuple[str, str, str, str, str]],
    words: tuple[str, ...],
    project: str | None,
    dataset: str | None,
    limit: int,
) -> NodeSearchResult:
    """Tables by a column every word is in, read from INFORMATION_SCHEMA (D490)."""
    best: dict[tuple[str, str, str], tuple[int, str, str]] = {}
    for where_project, where_dataset, table, kind, column in found:
        if (project is not None and where_project != project) or (dataset is not None and where_dataset != dataset):
            continue
        match = class_of_name(words, column)
        rank = 4 if match is None else class_rank(match)
        place = (where_project, where_dataset, table)
        if place not in best or rank < best[place][0]:
            best[place] = (rank, column[:MAX_EXCERPT_CHARACTERS], kind)
    ordered = sorted(best.items(), key=lambda one: (one[1][0], one[0][2], one[0][1]))
    matches = [
        NodeMatch(
            node=relation_node(where_project, where_dataset, {"tableReference": {"tableId": table}, "type": kind}),
            parent_id=dataset_id(where_project, where_dataset),
            location=f"{where_project}.{where_dataset}",
            excerpt=column,
        )
        for (where_project, where_dataset, table), (_, column, kind) in ordered[:limit]
    ]
    return NodeSearchResult(
        matches=matches,
        complete=len(ordered) <= limit,
        notice=say("Searched in every table of the billing project's location, by a query that bills at least 10 MB"),
    )


def _reports(words: tuple[str, ...], limit: int) -> NodeSearchResult:
    """The reports by the title a person reads, in the language of the request."""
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
