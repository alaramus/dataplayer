"""The tables of a region, then the region's reports (D511).

A table's id is its name; DynamoDB names hold letters, digits, `_`, `-` and
`.`, so a report's id, which begins with a backslash, is never one.
"""

from app.adapters.catalog import CatalogNode, ReportNode, TableNode
from app.adapters.content import NodeRepresentation
from app.adapters.dynamodb.reports import (
    REPORTS,
    SECTION_DESCRIPTION,
    SECTION_ID,
    SECTION_TITLE,
    Report,
    in_section,
    is_section,
    report_for,
)
from app.adapters.dynamodb.tables import DynamodbTables, TableFacts
from app.adapters.protocol import NodeNotFound
from app.adapters.row_cards import table_and_cards
from app.adapters.words import worded_titles
from app.core.translation import N_, say

TABLE_REPRESENTATION = NodeRepresentation(kind="table", title=N_("View as table"))
# What DescribeTable says of it, TTL beside: DynamoDB's answer to "what is this".
DEFINITION_REPRESENTATION = NodeRepresentation(kind="tree", title=N_("View the definition"))
# Every item whole, in DynamoDB's own JSON, a page at a time (D519).
DOCUMENTS_REPRESENTATION = NodeRepresentation(kind="documents", title=N_("View as documents"))
REPRESENTATIONS = [TABLE_REPRESENTATION, DOCUMENTS_REPRESENTATION, DEFINITION_REPRESENTATION]


def section_node() -> ReportNode:
    return ReportNode(
        id=SECTION_ID,
        name=say(SECTION_TITLE),
        description=say(SECTION_DESCRIPTION),
        has_children=True,
        representations=[],
    )


def report_node(report: Report) -> ReportNode:
    return ReportNode(
        id=report.node_id,
        name=say(report.title),
        description=say(report.description),
        has_children=False,
        representations=worded_titles(table_and_cards(TABLE_REPRESENTATION, report.card)),
    )


def table_node(name: str, facts: TableFacts | None = None) -> TableNode:
    return TableNode(
        id=name,
        name=name,
        has_children=False,
        row_count_estimate=None if facts is None else facts.item_count,
        size_bytes=None if facts is None else facts.size_bytes,
        representations=worded_titles(REPRESENTATIONS),
        describable=True,
        summarizable=True,
    )


class DynamodbCatalog:
    def __init__(self, tables: DynamodbTables) -> None:
        self._tables = tables

    async def list_children(self, node_id: str | None) -> list[CatalogNode]:
        if node_id is None or node_id == "":
            # Counts are not read here: each is a DescribeTable, and a region
            # may hold hundreds of tables. The summary and the report say them.
            # The section first: the screen lists a level's plain nodes in the
            # order given, and tables are plain here, not groupings that other
            # sources' sections come before.
            return [section_node(), *(table_node(name) for name in sorted(await self._tables.names()))]
        if is_section(node_id):
            return [report_node(report) for report in REPORTS]
        await self.path_to(node_id)
        return []

    async def path_to(self, node_id: str) -> list[CatalogNode]:
        if is_section(node_id):
            return [section_node()]
        if in_section(node_id):
            report = report_for(node_id)
            if report is None:
                raise NodeNotFound(node_id)
            return [section_node(), report_node(report)]
        facts = await self._tables.facts(node_id, sample=False)
        if facts is None:
            raise NodeNotFound(node_id)
        return [table_node(node_id, facts)]
