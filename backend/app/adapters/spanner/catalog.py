"""Walking Spanner: instances, their databases, schemas and tables (D528).

An instance is a folder; a database is a grouping called a database. The
database's own schema (`""` or `public`) is not a level: its tables and views
are the database's children, and each named schema is a grouping beside
them.
"""

from typing import Any

from app.adapters.catalog import (
    CatalogNode,
    DirectoryNode,
    SchemaNode,
    TableNode,
    ViewNode,
)
from app.adapters.protocol import NodeNotFound
from app.adapters.spanner.ids import (
    database_id,
    instance_id,
    named,
    schema_id,
    table_id,
)
from app.adapters.spanner.inspection import RelationRow, relation_rows, schema_names
from app.adapters.spanner.reports import (
    REPORTS,
    in_section,
    is_section,
    report_for,
    report_node,
    section_node,
)
from app.adapters.spanner.representations import (
    DDL_REPRESENTATION,
    TABLE_REPRESENTATION,
)
from app.adapters.spanner.session import Gone, SpannerSession
from app.adapters.spanner.sql import Dialect
from app.adapters.words import worded_titles


def short_name(path: str) -> str:
    """The last part of an admin resource name: `projects/p/instances/i` → `i`."""
    return path.rsplit("/", 1)[-1]


def instance_node(instance: str) -> DirectoryNode:
    return DirectoryNode(id=instance_id(instance), name=instance, has_children=True, representations=[])


def database_node(instance: str, database: str) -> SchemaNode:
    return SchemaNode(
        id=database_id(instance, database),
        name=database,
        term="database",
        has_children=True,
        representations=[],
    )


def schema_node(instance: str, database: str, schema: str) -> SchemaNode:
    return SchemaNode(
        id=schema_id(instance, database, schema),
        name=schema,
        has_children=True,
        representations=[],
    )


def relation_node(instance: str, database: str, row: RelationRow) -> CatalogNode:
    node = table_id(instance, database, row.schema, row.name)
    representations = worded_titles([TABLE_REPRESENTATION, DDL_REPRESENTATION])
    if row.is_view:
        return ViewNode(
            id=node,
            name=row.name,
            has_children=False,
            representations=representations,
            describable=True,
            summarizable=True,
        )
    return TableNode(
        id=node,
        name=row.name,
        has_children=False,
        representations=representations,
        describable=True,
        summarizable=True,
    )


class SpannerCatalog:
    def __init__(self, session: SpannerSession) -> None:
        self._session = session

    async def dialect(self, instance: str, database: str) -> Dialect:
        return Dialect.of(await self._session.dialect(instance, database))

    async def list_children(self, node_id: str | None) -> list[CatalogNode]:
        if node_id is None:
            instances = await self._session.instances()
            names = sorted(short_name(str(item.get("name") or "")) for item in instances)
            # The System section first, as every source's is (D533).
            return [section_node(), *[instance_node(name) for name in names]]
        if is_section(node_id):
            return [report_node(report) for report in REPORTS]
        if in_section(node_id):
            await self.path_to(node_id)
            return []
        try:
            where = named(node_id)
        except ValueError:
            raise NodeNotFound(node_id) from None
        if where.table is not None:
            await self.path_to(node_id)
            return []
        try:
            if where.database is None:
                if await self._session.instance(where.instance) is None:
                    raise NodeNotFound(node_id)
                databases = await self._session.databases(where.instance)
                names = sorted(short_name(str(item.get("name") or "")) for item in databases)
                return [database_node(where.instance, name) for name in names]
            dialect = await self.dialect(where.instance, where.database)
            rows = await relation_rows(self._session, where.instance, where.database)
            if where.schema is None:
                schemas = [
                    name
                    for name in await schema_names(self._session, where.instance, where.database)
                    if name != dialect.default_schema
                ]
                own = [row for row in rows if row.schema == dialect.default_schema]
                return [
                    *[schema_node(where.instance, where.database, name) for name in schemas],
                    *[relation_node(where.instance, where.database, row) for row in _sorted(own)],
                ]
            if where.schema == dialect.default_schema or where.schema not in await schema_names(
                self._session, where.instance, where.database
            ):
                raise NodeNotFound(node_id)
            inside = [row for row in rows if row.schema == where.schema]
            return [relation_node(where.instance, where.database, row) for row in _sorted(inside)]
        except Gone:
            raise NodeNotFound(node_id) from None

    async def path_to(self, node_id: str) -> list[CatalogNode]:
        """Every node from the root down to node_id, each confirmed by Spanner."""
        if in_section(node_id):
            if is_section(node_id):
                return [section_node()]
            report = report_for(node_id)
            if report is None:
                raise NodeNotFound(node_id)
            return [section_node(), report_node(report)]
        try:
            where = named(node_id)
        except ValueError:
            raise NodeNotFound(node_id) from None
        if await self._session.instance(where.instance) is None:
            raise NodeNotFound(node_id)
        path: list[CatalogNode] = [instance_node(where.instance)]
        if where.database is None:
            return path
        if await self._session.database(where.instance, where.database) is None:
            raise NodeNotFound(node_id)
        path.append(database_node(where.instance, where.database))
        if where.schema is None:
            return path
        dialect = await self.dialect(where.instance, where.database)
        if where.schema != dialect.default_schema:
            if where.schema not in await schema_names(self._session, where.instance, where.database):
                raise NodeNotFound(node_id)
            path.append(schema_node(where.instance, where.database, where.schema))
        if where.table is None:
            if where.schema == dialect.default_schema:
                raise NodeNotFound(node_id)
            return path
        rows = await relation_rows(self._session, where.instance, where.database)
        found = next((row for row in rows if row.schema == where.schema and row.name == where.table), None)
        if found is None:
            raise NodeNotFound(node_id)
        path.append(relation_node(where.instance, where.database, found))
        return path


def _sorted(rows: list[RelationRow]) -> list[RelationRow]:
    return sorted(rows, key=lambda row: row.name.lower())


def instance_summary(item: dict[str, Any]) -> str:
    """An instance's capacity and edition, as the Instances report says them."""
    units = item.get("processingUnits")
    kind = str(item.get("instanceType") or "")
    edition = str(item.get("edition") or "")
    parts = [part for part in (kind, edition, f"{units} PU" if units else "") if part]
    return " · ".join(parts)
