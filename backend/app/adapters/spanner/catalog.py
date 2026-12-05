"""Walking Spanner: instances, their databases, schemas and tables (D528).

An instance and a database are folders; every schema of a database is a
grouping in it, its own (`""` in GoogleSQL, `public` in PostgreSQL) included.
The catalog's groupings are one level deep and are where a new table goes, so
a database cannot be one: a schema inside it could then be neither opened nor
offered as a place.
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
from app.adapters.spanner.backups import SpannerBackups, backups_node, refusal_here
from app.adapters.spanner.ids import (
    database_id,
    in_backups,
    in_schedules,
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
from app.adapters.spanner.schedules import SpannerSchedules, schedules_node
from app.adapters.spanner.session import Gone, SpannerSession
from app.adapters.spanner.sql import Dialect
from app.adapters.words import worded_titles
from app.core.translation import N_, say


def short_name(path: str) -> str:
    """The last part of an admin resource name: `projects/p/instances/i` → `i`."""
    return path.rsplit("/", 1)[-1]


def instance_node(instance: str) -> DirectoryNode:
    return DirectoryNode(id=instance_id(instance), name=instance, has_children=True, representations=[])


def database_node(instance: str, database: str) -> DirectoryNode:
    return DirectoryNode(id=database_id(instance, database), name=database, has_children=True, representations=[])


def schema_node(instance: str, database: str, schema: str) -> SchemaNode:
    """A schema; GoogleSQL's own has no name, so it is called the default one."""
    return SchemaNode(
        id=schema_id(instance, database, schema),
        name=schema or say(DEFAULT_SCHEMA),
        has_children=True,
        representations=[],
    )


DEFAULT_SCHEMA = N_("Default schema")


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
        self.backups = SpannerBackups(session)
        self.schedules = SpannerSchedules(session)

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
        kept = in_backups(node_id)
        if kept is not None:
            if kept.backup is not None:
                await self.path_to(node_id)
                return []
            # The schedules first, as the Backups folder is first in the instance (D542).
            return [schedules_node(kept.instance), *await self.backups.list_children(kept.instance)]
        planned = in_schedules(node_id)
        if planned is not None:
            if planned.schedule is not None:
                await self.path_to(node_id)
                return []
            return list(await self.schedules.list_children(planned.instance))
        try:
            where = named(node_id)
        except ValueError:
            raise NodeNotFound(node_id) from None
        if where.table is not None:
            await self.path_to(node_id)
            return []
        try:
            if where.database is None:
                instance = await self._session.instance(where.instance)
                if instance is None:
                    raise NodeNotFound(node_id)
                databases = await self._session.databases(where.instance)
                names = sorted(short_name(str(item.get("name") or "")) for item in databases)
                # The instance's backups first, as the System section is first at the root (D540).
                folder = [backups_node(where.instance)] if refusal_here(self._session, instance) is None else []
                return [*folder, *[database_node(where.instance, name) for name in names]]
            dialect = await self.dialect(where.instance, where.database)
            schemas = await self._schemas(where.instance, where.database, dialect)
            if where.schema is None:
                return [schema_node(where.instance, where.database, name) for name in schemas]
            if where.schema not in schemas:
                raise NodeNotFound(node_id)
            rows = await relation_rows(self._session, where.instance, where.database)
            inside = [row for row in rows if row.schema == where.schema]
            return [relation_node(where.instance, where.database, row) for row in _sorted(inside)]
        except Gone:
            raise NodeNotFound(node_id) from None

    async def _schemas(self, instance: str, database: str, dialect: Dialect) -> list[str]:
        """The database's own schema first, then the named ones."""
        named_ones = [name for name in await schema_names(self._session, instance, database) if name != dialect.default_schema]
        return [dialect.default_schema, *named_ones]

    async def path_to(self, node_id: str) -> list[CatalogNode]:
        """Every node from the root down to node_id, each confirmed by Spanner."""
        if in_section(node_id):
            if is_section(node_id):
                return [section_node()]
            report = report_for(node_id)
            if report is None:
                raise NodeNotFound(node_id)
            return [section_node(), report_node(report)]
        kept = in_backups(node_id)
        if kept is not None:
            if not await self.backups.offered(kept.instance):
                raise NodeNotFound(node_id)
            path: list[CatalogNode] = [instance_node(kept.instance), backups_node(kept.instance)]
            if kept.backup is not None:
                path.append(await self.backups.node(kept.instance, kept.backup))
            return path
        planned = in_schedules(node_id)
        if planned is not None:
            if not await self.schedules.offered(planned.instance):
                raise NodeNotFound(node_id)
            path = [instance_node(planned.instance), backups_node(planned.instance), schedules_node(planned.instance)]
            if planned.database is not None and planned.schedule is not None:
                path.append(await self.schedules.node(planned.instance, planned.database, planned.schedule))
            return path
        try:
            where = named(node_id)
        except ValueError:
            raise NodeNotFound(node_id) from None
        if await self._session.instance(where.instance) is None:
            raise NodeNotFound(node_id)
        path = [instance_node(where.instance)]
        if where.database is None:
            return path
        if await self._session.database(where.instance, where.database) is None:
            raise NodeNotFound(node_id)
        path.append(database_node(where.instance, where.database))
        if where.schema is None:
            return path
        dialect = await self.dialect(where.instance, where.database)
        if where.schema not in await self._schemas(where.instance, where.database, dialect):
            raise NodeNotFound(node_id)
        path.append(schema_node(where.instance, where.database, where.schema))
        if where.table is None:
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
