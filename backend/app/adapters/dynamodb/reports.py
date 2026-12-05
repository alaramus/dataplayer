"""The reports a region's DynamoDB publishes about its tables (D55, D517).

Each is read whole from the describing calls, which bill nothing, and
filtered and sorted here (`listed`). A report's id begins with a backslash,
which a table's name never does.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from app.adapters.dynamodb.session import DynamodbSession
from app.adapters.dynamodb.tables import DynamodbTables, TableFacts
from app.adapters.fetch import FetchColumn, FetchRequest, FetchResult
from app.adapters.listed import listed_column, listed_page
from app.adapters.row_cards import (
    CardLayout,
    RowCard,
    SheetCard,
)
from app.core.translation import N_, say

SECTION_ID = "\\region"
SECTION_TITLE = N_("Region")
SECTION_DESCRIPTION = N_("What DynamoDB says of this region's tables")
# Tables a report describes at most: each is a request.
DESCRIBED_AT_MOST = 200

type Rows = list[list[str | None]]


@dataclass(frozen=True)
class Report:
    key: str
    title: str
    description: str
    columns: tuple[FetchColumn, ...]
    read: Callable[[DynamodbSession, DynamodbTables], Awaitable[Rows]]

    # How its rows are laid out as cards, where they read better so (D543).
    card: CardLayout | None = None

    @property
    def node_id(self) -> str:
        return f"{SECTION_ID}/{self.key}"


def _text(value: Any) -> str | None:
    return None if value is None else str(value)


async def _described(tables: DynamodbTables) -> list[TableFacts]:
    found: list[TableFacts] = []
    for name in (await tables.names())[:DESCRIBED_AT_MOST]:
        facts = await tables.facts(name, sample=False)
        if facts is not None:
            found.append(facts)
    return found


def _key_text(facts: TableFacts) -> str:
    return " + ".join(f"{part.name} ({part.tag})" for part in facts.keys)


async def _tables(_session: DynamodbSession, tables: DynamodbTables) -> Rows:
    return [
        [
            facts.name,
            facts.status,
            _key_text(facts),
            "on-demand" if facts.billing == "PAY_PER_REQUEST" else "provisioned",
            _text(facts.item_count),
            _text(facts.size_bytes),
            _text(sum(1 for one in facts.indexes if one.kind == "global")),
            _text(sum(1 for one in facts.indexes if one.kind == "local")),
            facts.ttl_attribute if facts.ttl_status == "ENABLED" else None,
            facts.table_class,
            "true" if facts.deletion_protection else "false",
            facts.created_at.isoformat() if facts.created_at else None,
        ]
        for facts in await _described(tables)
    ]


async def _capacity(_session: DynamodbSession, tables: DynamodbTables) -> Rows:
    rows: Rows = []
    for facts in await _described(tables):
        mode = "on-demand" if facts.billing == "PAY_PER_REQUEST" else "provisioned"
        rows.append([facts.name, None, mode, _text(facts.read_units), _text(facts.write_units)])
        for index in facts.indexes:
            if index.kind == "global":
                rows.append([facts.name, index.name, mode, _text(index.read_units), _text(index.write_units)])
    return rows


async def _indexes(_session: DynamodbSession, tables: DynamodbTables) -> Rows:
    return [
        [
            facts.name,
            index.name,
            index.kind,
            " + ".join(f"{part.name} ({part.tag})" for part in index.keys),
            index.projection,
            ", ".join(index.projected) or None,
            index.status,
            _text(index.item_count),
            _text(index.size_bytes),
        ]
        for facts in await _described(tables)
        for index in facts.indexes
    ]


async def _limits(session: DynamodbSession, _tables: DynamodbTables) -> Rows:
    answer = await session.call("describe_limits")
    return [
        [say("Read capacity of the account"), _text(answer.get("AccountMaxReadCapacityUnits"))],
        [say("Write capacity of the account"), _text(answer.get("AccountMaxWriteCapacityUnits"))],
        [say("Read capacity of a table"), _text(answer.get("TableMaxReadCapacityUnits"))],
        [say("Write capacity of a table"), _text(answer.get("TableMaxWriteCapacityUnits"))],
    ]


REPORTS: tuple[Report, ...] = (
    Report(
        key="tables",
        title=N_("Tables"),
        description=N_("Each table: its key, capacity mode, items, size, indexes and TTL"),
        columns=(
            listed_column("table", "string"),
            listed_column("status", "string"),
            listed_column("key", "string"),
            listed_column("capacity_mode", "string"),
            listed_column("items", "number", nullable=True),
            listed_column("size_bytes", "number", nullable=True),
            listed_column("global_indexes", "number"),
            listed_column("local_indexes", "number"),
            listed_column("ttl_attribute", "string", nullable=True),
            listed_column("table_class", "string", nullable=True),
            listed_column("deletion_protection", "boolean"),
            listed_column("created", "datetime", nullable=True),
        ),
        read=_tables,
        card=RowCard(title=("table",), subtitle="key", flags=("deletion_protection",), flags_name="state", opens=True),
    ),
    Report(
        key="capacity",
        title=N_("Capacity"),
        description=N_("Read and write capacity of each table and global index"),
        columns=(
            listed_column("table", "string"),
            listed_column("index", "string", nullable=True),
            listed_column("capacity_mode", "string"),
            listed_column("read_units", "number", nullable=True),
            listed_column("write_units", "number", nullable=True),
        ),
        read=_capacity,
        card=RowCard(title=("table", "index")),
    ),
    Report(
        key="indexes",
        title=N_("Indexes"),
        description=N_("Each secondary index: its key, projection, status, items and size"),
        columns=(
            listed_column("table", "string"),
            listed_column("index", "string"),
            listed_column("kind", "string"),
            listed_column("key", "string"),
            listed_column("projection", "string"),
            listed_column("attributes", "string", nullable=True),
            listed_column("status", "string", nullable=True),
            listed_column("items", "number", nullable=True),
            listed_column("size_bytes", "number", nullable=True),
        ),
        read=_indexes,
        card=RowCard(title=("table", "index"), opens=True),
    ),
    Report(
        key="limits",
        title=N_("Limits"),
        description=N_("The most capacity the account and one table may provision in this region"),
        columns=(listed_column("limit", "string"), listed_column("units", "number", nullable=True)),
        read=_limits,
        card=SheetCard(opens=True),
    ),
)


def is_section(node_id: str) -> bool:
    return node_id == SECTION_ID


def in_section(node_id: str) -> bool:
    return node_id.startswith("\\")


def report_for(node_id: str) -> Report | None:
    return next((one for one in REPORTS if one.node_id == node_id), None)


async def report_page(session: DynamodbSession, tables: DynamodbTables, report: Report, request: FetchRequest) -> FetchResult:
    columns = list(report.columns)
    rows = listed_page(columns, await report.read(session, tables), request.filters, request.sort)
    page = rows[request.offset : request.offset + request.limit]
    reason = say("A report is read, not changed")
    return FetchResult(
        columns=columns,
        rows=page,
        has_more=len(rows) > request.offset + request.limit,
        update_reason=reason,
        insert_reason=reason,
        delete_reason=reason,
        record_supported=False,
        record_reason=reason,
        page_commands=["download", "chart", "share"],
    )
