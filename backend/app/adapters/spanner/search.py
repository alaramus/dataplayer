"""Finding databases, schemas and tables by name, and tables by their columns (D202, D533).

Spanner has no search of its own, and its `INFORMATION_SCHEMA` costs nothing
to read, so a search walks the instances, their databases and each database's
tables and columns under the walk's bounds, and the shared word rule
(`class_of_name`) keeps the best.
"""

import asyncio
from collections.abc import AsyncIterator
from typing import Any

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
from app.adapters.spanner.catalog import (
    database_node,
    instance_node,
    relation_node,
    schema_node,
    short_name,
)
from app.adapters.spanner.ids import database_id, instance_id, named, schema_id
from app.adapters.spanner.inspection import RelationRow, relation_rows, schema_names
from app.adapters.spanner.reports import (
    REPORTS,
    SECTION_ID,
    SECTION_TITLE,
    in_section,
    is_section,
    report_node,
)
from app.adapters.spanner.session import Gone, SpannerSession
from app.adapters.spanner.sql import Dialect
from app.core.translation import say

# What a search is given when its caller gives it no clock: each database is a query.
OWN_SECONDS = 10.0
# Databases read at once.
AT_ONCE = 8
_BATCH = 1000
_COLUMNS = """
SELECT table_schema, table_name, column_name FROM information_schema.columns
WHERE table_schema NOT IN ('INFORMATION_SCHEMA', 'SPANNER_SYS', 'information_schema', 'spanner_sys', 'pg_catalog')
ORDER BY table_schema, table_name, ordinal_position
"""

type Place = tuple[str, str]


def _words(request: NodeSearchRequest) -> tuple[str, ...]:
    words = words_of(request.query)
    if not words:
        raise ValueError(say("A search needs something to look for"))
    return words


def _refused() -> ValueError:
    return ValueError(say("A search starts at the top, in an instance, a database, a schema or among the reports"))


def _location(instance: str, database: str, schema: str, dialect: Dialect) -> str:
    return f"{instance}.{database}" if schema == dialect.default_schema else f"{instance}.{database}.{schema}"


def _parent(instance: str, database: str, schema: str, dialect: Dialect) -> str:
    return database_id(instance, database) if schema == dialect.default_schema else schema_id(instance, database, schema)


class SpannerSearch:
    def __init__(self, session: SpannerSession) -> None:
        self._session = session

    async def _databases(self, instance: str) -> list[str]:
        try:
            return sorted(short_name(str(item.get("name") or "")) for item in await self._session.databases(instance))
        except (AdapterError, Gone):
            return []

    async def _scope(self, node_id: str | None) -> tuple[list[str], list[Place], str | None]:
        """The instances whose databases are named, the databases read, and a schema."""
        if node_id is None:
            instances = sorted(short_name(str(item.get("name") or "")) for item in await self._session.instances())
            places = [(instance, database) for instance in instances for database in await self._databases(instance)]
            return instances, places, None
        try:
            where = named(node_id)
        except ValueError:
            raise _refused() from None
        if where.table is not None:
            raise _refused()
        if await self._session.instance(where.instance) is None:
            raise NodeNotFound(node_id)
        if where.database is None:
            return [where.instance], [(where.instance, database) for database in await self._databases(where.instance)], None
        if await self._session.database(where.instance, where.database) is None:
            raise NodeNotFound(node_id)
        return [], [(where.instance, where.database)], where.schema

    async def _read(self, place: Place) -> tuple[Dialect, list[str], list[RelationRow]] | None:
        instance, database = place
        try:
            dialect = Dialect.of(await self._session.dialect(instance, database))
            return (
                dialect,
                await schema_names(self._session, instance, database),
                await relation_rows(self._session, instance, database),
            )
        except (AdapterError, Gone):
            return None

    async def search_nodes(self, request: NodeSearchRequest, bounds: SearchBounds | None = None) -> NodeSearchResult:
        words = _words(request)
        if is_section(request.node_id):
            return _reports(words, request.limit)
        if in_section(request.node_id):
            raise _refused()
        clock = bounds or SearchBounds.within(OWN_SECONDS)
        kept: Kept[NodeMatch] = Kept(request.limit)
        instances, places, only_schema = await self._scope(request.node_id)
        looked = 0
        stopped = False
        if request.node_id is None:
            for instance in instances:
                looked += 1
                if (found := class_of_name(words, instance)) is not None and kept.wants(found):
                    kept.add(found, NodeMatch(node=instance_node(instance), parent_id="", location=""))
        for instance, database in places:
            if only_schema is None and (found := class_of_name(words, database)) is not None and kept.wants(found):
                kept.add(
                    found,
                    NodeMatch(node=database_node(instance, database), parent_id=instance_id(instance), location=instance),
                )
        for start in range(0, len(places), AT_ONCE):
            if clock.over():
                stopped = True
                break
            chunk = places[start : start + AT_ONCE]
            for (instance, database), read in zip(chunk, await asyncio.gather(*(self._read(place) for place in chunk)), strict=True):
                if read is None:
                    continue
                dialect, schemas, rows = read
                looked += len(schemas) + len(rows)
                if only_schema is None:
                    for schema in schemas:
                        if schema != dialect.default_schema and (found := class_of_name(words, schema)) is not None and kept.wants(found):
                            kept.add(
                                found,
                                NodeMatch(
                                    node=schema_node(instance, database, schema),
                                    parent_id=database_id(instance, database),
                                    location=f"{instance}.{database}",
                                ),
                            )
                for row in rows:
                    if only_schema is not None and row.schema != only_schema:
                        continue
                    if (found := class_of_name(words, row.name)) is not None and kept.wants(found):
                        kept.add(
                            found,
                            NodeMatch(
                                node=relation_node(instance, database, row),
                                parent_id=_parent(instance, database, row.schema, dialect),
                                location=_location(instance, database, row.schema, dialect),
                            ),
                        )
        notice = None
        if stopped:
            notice = out_of_time(looked, "entries")
        elif kept.dropped:
            notice = say("The first {limit} matches; there may be more", limit=request.limit)
        return NodeSearchResult(matches=kept.items(), complete=not kept.dropped and not stopped, notice=notice)

    async def search_columns(self, request: NodeSearchRequest, bounds: SearchBounds | None = None) -> NodeSearchResult:
        """Tables by a column every word is in, read from each database's INFORMATION_SCHEMA."""
        words = _words(request)
        if in_section(request.node_id):
            return NodeSearchResult()
        clock = bounds or SearchBounds.within(OWN_SECONDS)
        _, places, only_schema = await self._scope(request.node_id)
        best: dict[tuple[str, str, str, str], tuple[int, str]] = {}
        dialects: dict[Place, Dialect] = {}
        rows_of: dict[Place, dict[tuple[str, str], RelationRow]] = {}
        stopped = False
        looked = 0

        async def columns(place: Place) -> list[list[Any]] | None:
            try:
                dialects[place] = Dialect.of(await self._session.dialect(*place))
                rows_of[place] = {(row.schema, row.name): row for row in await relation_rows(self._session, *place)}
                return (await self._session.query(place[0], place[1], _COLUMNS)).rows
            except (AdapterError, Gone):
                return None

        for start in range(0, len(places), AT_ONCE):
            if clock.over():
                stopped = True
                break
            chunk = places[start : start + AT_ONCE]
            for place, found_rows in zip(chunk, await asyncio.gather(*(columns(place) for place in chunk)), strict=True):
                for schema, table, column in found_rows or []:
                    looked += 1
                    schema, table, column = str(schema or ""), str(table), str(column)
                    if only_schema is not None and schema != only_schema:
                        continue
                    match = class_of_name(words, column)
                    if match is None:
                        continue
                    key = (*place, schema, table)
                    rank = class_rank(match)
                    if key not in best or rank < best[key][0]:
                        best[key] = (rank, column[:MAX_EXCERPT_CHARACTERS])
        ordered = sorted(best.items(), key=lambda one: (one[1][0], one[0][3].lower(), one[0][1]))
        matches = []
        for (instance, database, schema, table), (_, column) in ordered[: request.limit]:
            row = rows_of[(instance, database)].get((schema, table))
            if row is None:
                continue
            dialect = dialects[(instance, database)]
            matches.append(
                NodeMatch(
                    node=relation_node(instance, database, row),
                    parent_id=_parent(instance, database, schema, dialect),
                    location=_location(instance, database, schema, dialect),
                    excerpt=column,
                )
            )
        notice = out_of_time(looked, "entries") if stopped else None
        return NodeSearchResult(matches=matches, complete=len(ordered) <= request.limit and not stopped, notice=notice)

    async def enumerate_names(self, limit: int, bounds: SearchBounds) -> AsyncIterator[NameBatch]:
        """Every instance, database, schema and table, for a kept list (D213)."""
        names: list[KeptName] = []
        count = 0
        for item in await self._session.instances():
            instance = short_name(str(item.get("name") or ""))
            names.append(KeptName(node=instance_node(instance), parent_id="", location=""))
            count += 1
            try:
                databases = await self._session.databases(instance)
            except (AdapterError, Gone):
                yield NameBatch(names=names, unread=[instance_id(instance)])
                names = []
                continue
            for listed in databases:
                database = short_name(str(listed.get("name") or ""))
                if bounds.over() or count >= limit:
                    yield NameBatch(
                        names=names,
                        notice=(
                            say("Time ran out before every database was read")
                            if count < limit
                            else say("More than {limit} names; the first {limit} are kept", limit=f"{limit:,}")
                        ),
                    )
                    return
                names.append(
                    KeptName(node=database_node(instance, database), parent_id=instance_id(instance), location=instance)
                )
                count += 1
                read = await self._read((instance, database))
                if read is None:
                    yield NameBatch(names=names, unread=[database_id(instance, database)])
                    names = []
                    continue
                dialect, schemas, rows = read
                for schema in schemas:
                    if schema != dialect.default_schema and count < limit:
                        names.append(
                            KeptName(
                                node=schema_node(instance, database, schema),
                                parent_id=database_id(instance, database),
                                location=f"{instance}.{database}",
                            )
                        )
                        count += 1
                for row in rows[: max(0, limit - count)]:
                    names.append(
                        KeptName(
                            node=relation_node(instance, database, row),
                            parent_id=_parent(instance, database, row.schema, dialect),
                            location=_location(instance, database, row.schema, dialect),
                        )
                    )
                    count += 1
                if len(names) >= _BATCH:
                    yield NameBatch(names=names)
                    names = []
        if names:
            yield NameBatch(names=names)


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
