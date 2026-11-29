"""Walking BigQuery: projects, their datasets, their tables (D481).

A project is a folder walked into, a dataset a grouping called a dataset, and
a table, a view, a materialized view, an external table or a snapshot each
the catalog's own `table` or `view`. A dataset's routines and models are in a
Routines and a Models folder, there only when it holds one (D486). Datasets
and tables are cut at 10,000 a level (D199's bounds).
"""

from typing import Any

from app.adapters.bigquery.ids import (
    FOLDERS,
    Folder,
    dataset_id,
    folder_id,
    member_id,
    named,
    project_id,
    table_id,
)
from app.adapters.bigquery.paid import (
    PAID_REPORTS,
    allowed,
    paid_report_for,
    paid_report_node,
)
from app.adapters.bigquery.reports import (
    REPORTS,
    in_section,
    is_section,
    report_for,
    report_node,
    section_node,
)
from app.adapters.bigquery.representations import (
    DDL_REPRESENTATION,
    TABLE_REPRESENTATION,
)
from app.adapters.bigquery.session import BigquerySession, Gone, Listing
from app.adapters.catalog import (
    CatalogNode,
    DirectoryNode,
    MlModelNode,
    RoutineNode,
    SchemaNode,
    TableNode,
    ViewNode,
)
from app.adapters.protocol import AdapterError, NodeNotFound
from app.adapters.words import worded_titles
from app.core.translation import N_, say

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


FOLDER_TITLES: dict[Folder, str] = {"routines": N_("Routines"), "models": N_("Models")}

_ROUTINE_TYPES = {
    "SCALAR_FUNCTION": N_("Function"),
    "TABLE_VALUED_FUNCTION": N_("Table function"),
    "AGGREGATE_FUNCTION": N_("Aggregate function"),
    "PROCEDURE": N_("Procedure"),
}


def folder_node(project: str, dataset: str, folder: Folder) -> DirectoryNode:
    return DirectoryNode(
        id=folder_id(project, dataset, folder),
        name=say(FOLDER_TITLES[folder]),
        has_children=True,
        representations=[],
    )


def routine_node(project: str, dataset: str, item: dict[str, Any]) -> RoutineNode:
    name = str((item.get("routineReference") or {}).get("routineId") or "")
    kind = str(item.get("routineType") or "")
    words = say(_ROUTINE_TYPES[kind]) if kind in _ROUTINE_TYPES else kind
    language = str(item.get("language") or "")
    return RoutineNode(
        id=member_id(project, dataset, "routines", name),
        name=name,
        summary=f"{words} · {language}" if language and words else words or None,
        representations=worded_titles([DDL_REPRESENTATION]),
    )


def model_node(project: str, dataset: str, item: dict[str, Any]) -> MlModelNode:
    name = str((item.get("modelReference") or {}).get("modelId") or "")
    return MlModelNode(
        id=member_id(project, dataset, "models", name),
        name=name,
        # BigQuery's own word, as a table's caption is.
        summary=str(item.get("modelType") or "") or None,
        representations=worded_titles([DDL_REPRESENTATION]),
    )


def member_node(project: str, dataset: str, folder: Folder, item: dict[str, Any]) -> CatalogNode:
    if folder == "routines":
        return routine_node(project, dataset, item)
    return model_node(project, dataset, item)


class BigqueryCatalog:
    def __init__(self, session: BigquerySession) -> None:
        self._session = session

    async def list_children(self, node_id: str | None) -> list[CatalogNode]:
        if node_id is None:
            # The System section first, as every source's is (D487).
            roots: list[CatalogNode] = [project_node(project) for project in await self._session.projects()]
            return [section_node(), *roots]
        if is_section(node_id):
            free: list[CatalogNode] = [report_node(report) for report in REPORTS]
            # The paid reports only where the connection allows them (D490).
            paid = [paid_report_node(report) for report in PAID_REPORTS] if allowed(self._session) else []
            return [*free, *paid]
        if in_section(node_id):
            await self.path_to(node_id)
            return []
        where = named(node_id)
        if where.table is not None or where.member is not None:
            await self.path_to(node_id)
            return []
        folders: list[CatalogNode] = []
        try:
            if where.folder is not None and where.dataset is not None:
                await self.path_to(node_id)
                found = await self._members(where.project, where.dataset, where.folder)
                members = [member_node(where.project, where.dataset, where.folder, item) for item in found.items]
                return sorted(members, key=lambda node: node.name.lower())
            if where.dataset is None:
                listing = await self._session.datasets(where.project)
                nodes: list[CatalogNode] = [
                    dataset_node(where.project, str((item.get("datasetReference") or {}).get("datasetId")))
                    for item in listing.items
                ]
            else:
                listing = await self._session.tables(where.project, where.dataset)
                nodes = [relation_node(where.project, where.dataset, item) for item in listing.items]
                folders = [
                    folder_node(where.project, where.dataset, folder)
                    for folder in FOLDERS
                    if await self._holds(where.project, where.dataset, folder)
                ]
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
        return folders + sorted(nodes, key=lambda node: node.name.lower())

    async def _members(self, project: str, dataset: str, folder: Folder, at_most: int | None = None) -> Listing:
        if folder == "routines":
            return await self._session.routines(project, dataset, at_most=at_most)
        return await self._session.models(project, dataset, at_most=at_most)

    async def _holds(self, project: str, dataset: str, folder: Folder) -> bool:
        """Whether the dataset holds a routine or a model, read with one of each.

        A refusal leaves the folder out rather than failing the dataset's
        tables: the emulator answers 500 for routines (D489).
        """
        try:
            return bool((await self._members(project, dataset, folder, at_most=1)).items)
        except (AdapterError, Gone):
            return False

    async def path_to(self, node_id: str) -> list[CatalogNode]:
        """Every node from the root down to node_id, each confirmed by Google."""
        if in_section(node_id):
            report = report_for(node_id)
            if is_section(node_id):
                return [section_node()]
            if report is not None:
                return [section_node(), report_node(report)]
            paid = paid_report_for(node_id)
            if paid is None or not allowed(self._session):
                raise NodeNotFound(node_id)
            return [section_node(), paid_report_node(paid)]
        where = named(node_id)
        if where.project not in await self._session.projects():
            raise NodeNotFound(node_id)
        path: list[CatalogNode] = [project_node(where.project)]
        if where.dataset is None:
            return path
        if await self._session.dataset(where.project, where.dataset) is None:
            raise NodeNotFound(node_id)
        path.append(dataset_node(where.project, where.dataset))
        if where.folder is not None:
            path.append(folder_node(where.project, where.dataset, where.folder))
            if where.member is None:
                return path
            if where.folder == "routines":
                member = await self._session.routine(where.project, where.dataset, where.member)
            else:
                member = await self._session.model(where.project, where.dataset, where.member)
            if member is None:
                raise NodeNotFound(node_id)
            path.append(member_node(where.project, where.dataset, where.folder, member))
            return path
        if where.table is None:
            return path
        found = await self._session.table(where.project, where.dataset, where.table)
        if found is None:
            raise NodeNotFound(node_id)
        path.append(relation_node(where.project, where.dataset, found))
        return path
