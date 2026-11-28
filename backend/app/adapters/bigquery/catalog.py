"""Walking BigQuery: projects, their datasets, their tables (D481).

A project is a folder walked into, a dataset a grouping called a dataset, and
a table, a view, a materialized view, an external table or a snapshot each
the catalog's own `table` or `view`. Datasets and tables are cut at 10,000 a
level (D199's bounds).
"""

from typing import Any

from app.adapters.bigquery.ids import dataset_id, named, project_id, table_id
from app.adapters.bigquery.session import BigquerySession, Gone
from app.adapters.catalog import (
    CatalogNode,
    DirectoryNode,
    SchemaNode,
    TableNode,
    ViewNode,
)
from app.adapters.content import NodeRepresentation
from app.adapters.protocol import AdapterError, NodeNotFound
from app.adapters.words import worded_titles
from app.core.translation import N_, say

TABLE_REPRESENTATION = NodeRepresentation(kind="table", title=N_("View as table"))
DDL_REPRESENTATION = NodeRepresentation(kind="sql", title=N_("View DDL"))

VIEW_TYPES = frozenset({"VIEW", "MATERIALIZED_VIEW"})


def project_node(project: str) -> DirectoryNode:
    return DirectoryNode(id=project_id(project), name=project, has_children=True, representations=[])


def dataset_node(project: str, dataset: str) -> SchemaNode:
    return SchemaNode(
        id=dataset_id(project, dataset),
        name=dataset,
        term="dataset",
        has_children=True,
        representations=[],
    )


def relation_node(project: str, dataset: str, item: dict[str, Any]) -> CatalogNode:
    """One entry of `tables.list`, or the answer of `tables.get`."""
    name = str((item.get("tableReference") or {}).get("tableId") or "")
    kind = str(item.get("type") or "TABLE")
    representations = worded_titles([TABLE_REPRESENTATION, DDL_REPRESENTATION])
    if kind in VIEW_TYPES:
        return ViewNode(
            id=table_id(project, dataset, name),
            name=name,
            has_children=False,
            is_materialized=kind == "MATERIALIZED_VIEW",
            representations=representations,
            describable=True,
            summarizable=True,
        )
    rows, size = item.get("numRows"), item.get("numBytes")
    return TableNode(
        id=table_id(project, dataset, name),
        name=name,
        has_children=False,
        # `tables.list` counts nothing; `tables.get` does (D481).
        row_count_estimate=None if rows is None else int(rows),
        size_bytes=None if size is None else int(size),
        representations=representations,
        describable=True,
        summarizable=True,
    )


class BigqueryCatalog:
    def __init__(self, session: BigquerySession) -> None:
        self._session = session

    async def list_children(self, node_id: str | None) -> list[CatalogNode]:
        if node_id is None:
            return [project_node(project) for project in await self._session.projects()]
        where = named(node_id)
        if where.table is not None:
            await self.path_to(node_id)
            return []
        try:
            if where.dataset is None:
                listing = await self._session.datasets(where.project)
                nodes: list[CatalogNode] = [
                    dataset_node(where.project, str((item.get("datasetReference") or {}).get("datasetId")))
                    for item in listing.items
                ]
            else:
                listing = await self._session.tables(where.project, where.dataset)
                nodes = [relation_node(where.project, where.dataset, item) for item in listing.items]
        except Gone:
            raise NodeNotFound(node_id) from None
        except AdapterError as failure:
            if where.dataset is None and failure.error_kind == "auth":
                # A project in "more projects" the account may not list is a
                # typo or a missing role; said on it rather than hidden (D481).
                raise AdapterError(
                    "auth",
                    say(
                        'The account may not list the datasets of "{project}"; '
                        "check the name and its BigQuery role there",
                        project=where.project,
                    ),
                ) from None
            raise
        return sorted(nodes, key=lambda node: node.name.lower())

    async def path_to(self, node_id: str) -> list[CatalogNode]:
        """Every node from the root down to node_id, each confirmed by Google."""
        where = named(node_id)
        if where.project not in await self._session.projects():
            raise NodeNotFound(node_id)
        path: list[CatalogNode] = [project_node(where.project)]
        if where.dataset is None:
            return path
        if await self._session.dataset(where.project, where.dataset) is None:
            raise NodeNotFound(node_id)
        path.append(dataset_node(where.project, where.dataset))
        if where.table is None:
            return path
        found = await self._session.table(where.project, where.dataset, where.table)
        if found is None:
            raise NodeNotFound(node_id)
        path.append(relation_node(where.project, where.dataset, found))
        return path
