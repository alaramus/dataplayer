"""Spanner's System section: instances, databases, DDL operations and statistics (D55, D533).

Read like tables, whole, and narrowed here (`listed.py`). The first three come
from the admin API; the last three from each database's `SPANNER_SYS` views,
which the emulator does not keep (*checked*: GoogleSQL answers an internal
error, PostgreSQL "relation does not exist"), so on the emulator they are
empty and say so.

The section's id begins with a backslash, which no instance id holds (D528).
"""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from app.adapters.catalog import ReportNode
from app.adapters.export import ExportRequest
from app.adapters.fetch import FetchColumn, FetchRequest, FetchResult, PageCommand
from app.adapters.listed import listed_column, listed_page
from app.adapters.protocol import AdapterError, NodeNotFound
from app.adapters.row_cards import (
    CardLayout,
    RowCard,
    table_and_cards,
)
from app.adapters.spanner.representations import TABLE_REPRESENTATION
from app.adapters.spanner.session import Gone, SpannerSession, database_path
from app.adapters.spanner.sql import Dialect
from app.adapters.spanner.types import cell
from app.adapters.words import worded_titles
from app.core.translation import N_, say

SECTION_ID = "\\system"
SECTION_TITLE = N_("System")
SECTION_DESCRIPTION = N_("What Spanner says about its instances and databases")

# Databases read at once for a report that asks each of them.
_AT_ONCE = 8
# The DDL operations of each database, the newest first.
OPERATIONS_SHOWN = 50
_PAGE: list[PageCommand] = ["download", "chart", "share"]

type Row = list[str | None]


@dataclass(frozen=True)
class Listed:
    """A report read whole: its rows, and what is said above them."""

    columns: list[FetchColumn]
    rows: list[Row]
    notice: str | None = None
    refresh_seconds: int | None = None


def _short(path: Any) -> str:
    return str(path or "").rsplit("/", 1)[-1]


def _text(value: Any) -> str | None:
    return None if value in (None, "") else str(value)


INSTANCE_COLUMNS = [
    listed_column("instance", "string"),
    listed_column("name", "string", nullable=True),
    listed_column("config", "string", nullable=True),
    listed_column("edition", "string", nullable=True),
    listed_column("kind", "string", nullable=True),
    listed_column("processing_units", "number", nullable=True),
    listed_column("nodes", "number", nullable=True),
    listed_column("state", "string", nullable=True),
    listed_column("created", "datetime", nullable=True),
    listed_column("expires", "datetime", nullable=True),
]
DATABASE_COLUMNS = [
    listed_column("instance", "string"),
    listed_column("database", "string"),
    listed_column("dialect", "string"),
    listed_column("state", "string", nullable=True),
    listed_column("version_retention", "string", nullable=True),
    listed_column("earliest_version", "datetime", nullable=True),
    listed_column("drop_protection", "boolean"),
    listed_column("created", "datetime", nullable=True),
]
OPERATION_COLUMNS = [
    listed_column("instance", "string"),
    listed_column("database", "string"),
    listed_column("kind", "string"),
    listed_column("committed", "datetime", nullable=True),
    listed_column("statement", "string", nullable=True),
    listed_column("progress", "number", nullable=True),
    listed_column("done", "boolean"),
    listed_column("error", "string", nullable=True),
    listed_column("operation", "string"),
]
# What an operation's metadata type says it is (D541); a DDL batch is said statement by statement.
_KINDS = {
    "CreateBackupMetadata": "backup",
    "CopyBackupMetadata": "copy",
    "RestoreDatabaseMetadata": "restore",
    "OptimizeRestoredDatabaseMetadata": "optimize",
}


def _units(item: dict[str, Any]) -> str | None:
    """Processing units: the instance's own, or the sum over its replicas (checked:
    a free instance says them only per replica)."""
    if item.get("processingUnits"):
        return str(item["processingUnits"])
    replicas = [one.get("processingUnits") for one in item.get("replicaComputeCapacity") or [] if isinstance(one, dict)]
    counted = [int(one) for one in replicas if one]
    return str(sum(counted)) if counted else None


def instance_row(item: dict[str, Any]) -> Row:
    free = item.get("freeInstanceMetadata") or {}
    return [
        _short(item.get("name")),
        _text(item.get("displayName")),
        _text(_short(item.get("config"))),
        _text(item.get("edition")),
        _text(item.get("instanceType")),
        _units(item),
        _text(item.get("nodeCount")),
        _text(item.get("state")),
        _text(item.get("createTime")),
        _text(free.get("expireTime")) if isinstance(free, dict) else None,
    ]


def database_row(instance: str, item: dict[str, Any]) -> Row:
    dialect = Dialect.of(str(item.get("databaseDialect") or "GOOGLE_STANDARD_SQL"))
    # Left out of the answer when it is off (checked).
    protection = bool(item.get("enableDropProtection"))
    return [
        instance,
        _short(item.get("name")),
        dialect.title,
        _text(item.get("state")),
        _text(item.get("versionRetentionPeriod")),
        _text(item.get("earliestVersionTime")),
        "true" if protection else "false",
        _text(item.get("createTime")),
    ]


async def _databases_of(session: SpannerSession) -> list[tuple[str, dict[str, Any]]]:
    found: list[tuple[str, dict[str, Any]]] = []
    for item in await session.instances():
        instance = _short(item.get("name"))
        try:
            found.extend((instance, database) for database in await session.databases(instance))
        except (AdapterError, Gone):
            continue
    return found


async def _instances(session: SpannerSession) -> Listed:
    return Listed(INSTANCE_COLUMNS, [instance_row(item) for item in await session.instances()])


async def _databases(session: SpannerSession) -> Listed:
    return Listed(DATABASE_COLUMNS, [database_row(instance, item) for instance, item in await _databases_of(session)])


def operation_rows(instance: str, database: str, operation: dict[str, Any]) -> list[Row]:
    """One row per statement of a DDL operation, with the moment it was kept,
    and one per backup, copy, restore or optimization (D541)."""
    metadata = operation.get("metadata") or {}
    kind = str(metadata.get("@type") or "").rsplit(".", 1)[-1]
    error = operation.get("error") or {}
    message = _text(error.get("message")) if isinstance(error, dict) else None
    name = _short(operation.get("name"))
    done = "true" if operation.get("done") else "false"
    if kind in _KINDS:
        return [_long_row(instance, database, _KINDS[kind], metadata, done, message, name)]
    if kind != "UpdateDatabaseDdlMetadata":
        return []
    statements = [str(one) for one in metadata.get("statements") or []]
    stamps = [str(one) for one in metadata.get("commitTimestamps") or []]
    rows: list[Row] = []
    for index, statement in enumerate(statements):
        committed = stamps[index] if index < len(stamps) else None
        # The error belongs to the first statement Spanner did not keep.
        failed = message if committed is None and index == len(stamps) else None
        rows.append([instance, database, "ddl", committed, statement, None, done, failed, name])
    return rows


def _long_row(
    instance: str, database: str, kind: str, metadata: dict[str, Any], done: str, error: str | None, name: str
) -> Row:
    """A backup made or copied, a database restored or optimized: what, how far, when it ended."""
    progress = metadata.get("progress") or {}
    progress = progress if isinstance(progress, dict) else {}
    what = {
        "backup": lambda: say("Backup {name} of {database}", name=_short(metadata.get("name")), database=_short(metadata.get("database"))),
        "copy": lambda: say("Copy {name} of {source}", name=_short(metadata.get("name")), source=_short(metadata.get("sourceBackup"))),
        "restore": lambda: say(
            "Restore {backup} into {name}",
            backup=_short((metadata.get("backupInfo") or {}).get("backup")),
            name=_short(metadata.get("name")),
        ),
        "optimize": lambda: say("Optimize the restored {name}", name=_short(metadata.get("name"))),
    }[kind]()
    if metadata.get("cancelTime"):
        error = error or say("Cancelled")
    # Spanner leaves the percentage out until it has one (checked).
    percent = _text(progress.get("progressPercent")) or ("100" if done == "true" and error is None else None)
    return [instance, database, kind, _text(progress.get("endTime")), what, percent, done, error, name]


async def _operations(session: SpannerSession) -> Listed:
    """Each database's own list (`…/databases/d/operations`): the instance's
    `databaseOperations` is not in the emulator (checked: 501)."""
    project = await session.project()
    gate = asyncio.Semaphore(_AT_ONCE)

    async def of(instance: str, database: str) -> list[Row]:
        async with gate:
            try:
                answer = await session.call(
                    "GET",
                    f"/{database_path(project, instance, database)}/operations",
                    params={"pageSize": OPERATIONS_SHOWN},
                )
            except (AdapterError, Gone):
                return []
        rows: list[Row] = []
        for operation in answer.get("operations") or []:
            if isinstance(operation, dict):
                rows.extend(operation_rows(instance, database, operation))
        return rows

    async def backups_of(item: dict[str, Any]) -> list[Row]:
        """The instance's backup and copy operations; a free instance and the emulator keep none."""
        instance = _short(item.get("name"))
        if session.emulated or item.get("instanceType") == "FREE_INSTANCE":
            return []
        async with gate:
            try:
                answer = await session.call(
                    "GET", f"/projects/{project}/instances/{instance}/backupOperations", params={"pageSize": OPERATIONS_SHOWN}
                )
            except (AdapterError, Gone):
                return []
        rows: list[Row] = []
        for operation in answer.get("operations") or []:
            if isinstance(operation, dict):
                metadata = operation.get("metadata") or {}
                database = _short(metadata.get("database")) if isinstance(metadata, dict) else ""
                rows.extend(operation_rows(instance, database, operation))
        return rows

    found = await _databases_of(session)
    gathered = await asyncio.gather(
        *(of(instance, _short(item.get("name"))) for instance, item in found),
        *(backups_of(item) for item in await session.instances()),
    )
    every = [row for rows in gathered for row in rows]
    # What is still running first, then the newest finished.
    rows = [
        *[row for row in every if row[6] != "true"],
        *sorted((row for row in every if row[6] == "true"), key=lambda row: row[3] or "", reverse=True),
    ]
    return Listed(OPERATION_COLUMNS, rows)


@dataclass(frozen=True)
class Statistic:
    """A `SPANNER_SYS` view read in every database, its columns as it names them."""

    view: str
    columns: tuple[str, ...]
    order: str
    latest: bool = False


QUERIES = Statistic(
    "QUERY_STATS_TOP_HOUR",
    (
        "interval_end", "text", "execution_count", "avg_latency_seconds", "avg_cpu_seconds",
        "avg_rows", "avg_rows_scanned", "avg_bytes", "all_failed_execution_count", "request_tag",
    ),
    "interval_end DESC, avg_cpu_seconds DESC",
)
ACTIVE = Statistic(
    "OLDEST_ACTIVE_QUERIES",
    ("start_time", "text", "transaction_type", "priority", "client_ip_address", "user_agent_header", "query_id"),
    "start_time",
)
SIZES = Statistic(
    "TABLE_SIZES_STATS_1HOUR",
    ("interval_end", "table_name", "used_bytes", "used_ssd_bytes", "used_hdd_bytes"),
    "used_bytes DESC",
    latest=True,
)


def _statistic_sql(statistic: Statistic, dialect: Dialect) -> str:
    view = f"SPANNER_SYS.{statistic.view}" if not dialect.postgres else f"spanner_sys.{statistic.view.lower()}"
    where = ""
    if statistic.latest:
        where = f" WHERE interval_end = (SELECT MAX(interval_end) FROM {view})"  # noqa: S608 - fixed names
    return f"SELECT {', '.join(statistic.columns)} FROM {view}{where} ORDER BY {statistic.order}"  # noqa: S608 - fixed names


def _statistic_columns(statistic: Statistic) -> list[FetchColumn]:
    def category(name: str) -> Any:
        if name in ("interval_end", "start_time"):
            return "datetime"
        if name.startswith(("avg_", "used_")) or name.endswith("_count"):
            return "number"
        return "string"

    return [
        listed_column("instance", "string"),
        listed_column("database", "string"),
        *[listed_column(name, category(name), nullable=True) for name in statistic.columns],
    ]


def _statistic(statistic: Statistic) -> Callable[[SpannerSession], Awaitable[Listed]]:
    async def read(session: SpannerSession) -> Listed:
        columns = _statistic_columns(statistic)
        if session.emulated:
            return Listed(columns, [], say("The Spanner emulator keeps no statistics"))
        gate = asyncio.Semaphore(_AT_ONCE)
        unread: list[str] = []

        async def of(instance: str, item: dict[str, Any]) -> list[Row]:
            database = _short(item.get("name"))
            dialect = Dialect.of(str(item.get("databaseDialect") or "GOOGLE_STANDARD_SQL"))
            async with gate:
                try:
                    answer = await session.query(instance, database, _statistic_sql(statistic, dialect))
                except (AdapterError, Gone):
                    unread.append(f"{instance}.{database}")
                    return []
            return [[instance, database, *[cell(field.get("type") or {}, value) for field, value in zip(answer.fields, row, strict=True)]] for row in answer.rows]

        found = await _databases_of(session)
        gathered = await asyncio.gather(*(of(instance, item) for instance, item in found))
        notice = say("Not read: {names}", names=", ".join(sorted(unread))) if unread else None
        return Listed(columns, [row for rows in gathered for row in rows], notice, refresh_seconds=60 if statistic is ACTIVE else None)

    return read


def page(request: FetchRequest, listed: Listed) -> FetchResult:
    selected = listed_page(listed.columns, listed.rows, request.filters, request.sort)
    end = request.offset + request.limit
    reason = listed.notice or say("A report is read, not changed")
    return FetchResult(
        columns=listed.columns,
        rows=selected[request.offset : end],
        has_more=len(selected) > end,
        update_reason=reason,
        insert_reason=reason,
        delete_reason=reason,
        record_supported=False,
        record_reason=reason,
        refresh_seconds=listed.refresh_seconds,
        page_commands=list(_PAGE),
    )


@dataclass(frozen=True)
class SystemReport:
    key: str
    title: str
    description: str
    read: Callable[[SpannerSession], Awaitable[Listed]]

    # How its rows are laid out as cards, where they read better so (D543).
    card: CardLayout | None = None

    @property
    def node_id(self) -> str:
        return f"{SECTION_ID}/{self.key}"


REPORTS: tuple[SystemReport, ...] = (
    SystemReport(
        "instances",
        N_("Instances"),
        N_("The project's instances: their configuration, edition, capacity and state"),
        _instances,
        card=RowCard(title=("instance",), subtitle="config", opens=True),
    ),
    SystemReport(
        "databases",
        N_("Databases"),
        N_("Every database: its dialect, state, version retention and drop protection"),
        _databases,
        card=RowCard(title=("instance", "database"), joiner="/", subtitle="dialect", flags=("drop_protection",), flags_name="state", opens=True),
    ),
    SystemReport(
        "operations",
        N_("Operations"),
        N_("Structure changes statement by statement, and backups made, copied and restored: how far, when done, what was refused"),
        _operations,
        card=RowCard(title=("instance", "database"), joiner="/", subtitle="kind", code=("statement",)),
    ),
    SystemReport(
        "queries",
        N_("Queries by the hour"),
        N_("Spanner's statistics of the queries of each recent hour: how often, how long, how much"),
        _statistic(QUERIES),
        card=RowCard(title=("database",), subtitle="interval_end", code=("text",)),
    ),
    SystemReport(
        "active",
        N_("Running queries"),
        N_("The queries running now, the oldest first"),
        _statistic(ACTIVE),
        card=RowCard(title=("query_id",), subtitle="transaction_type", code=("text",)),
    ),
    SystemReport(
        "table_sizes",
        N_("Table sizes"),
        N_("How much storage each table and index used in the last hour Spanner counted"),
        _statistic(SIZES),
        card=RowCard(title=("database", "table_name")),
    ),
)
_BY_ID = {report.node_id: report for report in REPORTS}


def is_section(node_id: str | None) -> bool:
    return node_id == SECTION_ID


def in_section(node_id: str | None) -> bool:
    return node_id == SECTION_ID or (node_id or "").startswith(f"{SECTION_ID}/")


def report_for(node_id: str | None) -> SystemReport | None:
    return _BY_ID.get(node_id or "")


def section_node() -> ReportNode:
    return ReportNode(
        id=SECTION_ID,
        name=say(SECTION_TITLE),
        description=say(SECTION_DESCRIPTION),
        has_children=True,
        representations=[],
    )


def report_node(report: SystemReport) -> ReportNode:
    return ReportNode(
        id=report.node_id,
        name=say(report.title),
        description=say(report.description),
        has_children=False,
        representations=worded_titles(table_and_cards(TABLE_REPRESENTATION, report.card)),
    )


async def read_report(session: SpannerSession, node_id: str) -> Listed:
    report = report_for(node_id)
    if report is None:
        raise NodeNotFound(node_id)
    return await report.read(session)


def exported(listed: Listed, request: ExportRequest) -> list[Row]:
    """Every row of a report, narrowed as the grid was, in the asked order."""
    names = [column.name for column in listed.columns]
    unknown = [name for name in request.columns if name not in names]
    if unknown:
        raise ValueError(say("Unknown column: {column}", column=unknown[0]))
    order = [names.index(name) for name in request.columns]
    selected = listed_page(listed.columns, listed.rows, request.filters, request.sort)
    return [[row[index] for index in order] for row in selected]
