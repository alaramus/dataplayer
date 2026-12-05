"""BigQuery's System section: Jobs, Datasets and Locations (D55, D487).

Read like tables, every one from an API that costs nothing — `jobs.list`,
`datasets.list` and `datasets.get`, a list written here — and never from
`INFORMATION_SCHEMA`, each query of which bills at least 10 MB. Rows are read
whole and narrowed here (`listed.py`).

The section's id begins with a backslash followed by a letter, which a
project's id never does: `database_id` writes every backslash as two (D229).
"""

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from app.adapters.bigquery.locations import LOCATIONS, MULTI_REGIONS
from app.adapters.bigquery.representations import TABLE_REPRESENTATION
from app.adapters.bigquery.session import BigquerySession, Gone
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
from app.adapters.words import worded_titles
from app.core.translation import N_, say

SECTION_ID = "\\system"
SECTION_TITLE = N_("System")
SECTION_DESCRIPTION = N_("What BigQuery says about these projects, read without a query")

# The jobs of the last day, at most this many; the datasets described.
JOBS_SHOWN = 2_000
DATASETS_SHOWN = 500
# Datasets described at once, each by two calls.
_AT_ONCE = 8
_PAGE: list[PageCommand] = ["download", "chart", "share"]

type Row = list[str | None]


@dataclass(frozen=True)
class Listed:
    """A report read whole: its rows, and what is said above them."""

    columns: list[FetchColumn]
    rows: list[Row]
    notice: str | None = None
    refresh_seconds: int | None = None

JOB_COLUMNS = [
    listed_column("started", "datetime", nullable=True),
    listed_column("kind", "string"),
    listed_column("state", "string"),
    listed_column("user", "string", nullable=True),
    listed_column("statement", "string", nullable=True),
    listed_column("seconds", "number", nullable=True),
    listed_column("bytes_processed", "number", nullable=True),
    listed_column("bytes_billed", "number", nullable=True),
    listed_column("slot_ms", "number", nullable=True),
    listed_column("cache", "boolean", nullable=True),
    listed_column("error", "string", nullable=True),
    listed_column("location", "string", nullable=True),
    listed_column("id", "string"),
]
DATASET_COLUMNS = [
    listed_column("project", "string"),
    listed_column("dataset", "string"),
    listed_column("location", "string", nullable=True),
    listed_column("tables", "number", nullable=True),
    listed_column("default_expiry_days", "number", nullable=True),
    listed_column("created", "datetime", nullable=True),
    listed_column("modified", "datetime", nullable=True),
    listed_column("description", "string", nullable=True),
]
LOCATION_COLUMNS = [
    listed_column("location", "string"),
    listed_column("kind", "string"),
]


def instant(milliseconds: Any) -> str | None:
    """Google's milliseconds since the epoch as an ISO instant in UTC."""
    if milliseconds in (None, ""):
        return None
    return datetime.fromtimestamp(int(milliseconds) / 1000, UTC).isoformat().replace("+00:00", "Z")


def _number(value: Any) -> str | None:
    return None if value in (None, "") else str(value)


def job_row(job: dict[str, Any]) -> Row:
    statistics = job.get("statistics") or {}
    query = statistics.get("query") or {}
    status = job.get("status") or {}
    reference = job.get("jobReference") or {}
    started = statistics.get("startTime") or statistics.get("creationTime")
    ended = statistics.get("endTime")
    seconds = None
    if started and ended:
        seconds = f"{(int(ended) - int(started)) / 1000:.3f}"
    error = status.get("errorResult") or {}
    cache = query.get("cacheHit")
    return [
        instant(started),
        str((job.get("configuration") or {}).get("jobType") or ""),
        str(status.get("state") or ""),
        str(job.get("user_email") or "") or None,
        str(query.get("statementType") or "") or None,
        seconds,
        _number(statistics.get("totalBytesProcessed")),
        _number(query.get("totalBytesBilled")),
        _number(statistics.get("totalSlotMs")),
        None if cache is None else ("true" if cache else "false"),
        str(error.get("message") or "") or None,
        str(reference.get("location") or "") or None,
        str(reference.get("jobId") or ""),
    ]


async def read_jobs(session: BigquerySession, since_ms: int, at_most: int) -> tuple[list[dict[str, Any]], bool]:
    """The billing project's jobs since a moment, everybody's when allowed.

    `allUsers` needs a role the account may not hold; then its own jobs are
    listed, which any Job User may read.
    """
    project = await session.billing_project()
    params: dict[str, Any] = {
        "projection": "full",
        "minCreationTime": str(since_ms),
        "maxResults": 1000,
        "allUsers": "true",
    }
    jobs: list[dict[str, Any]] = []
    token: str | None = None
    while True:
        asked = {**params, **({"pageToken": token} if token else {})}
        try:
            answer = await session.call("GET", f"/projects/{project}/jobs", params=asked)
        except AdapterError as refused:
            if refused.error_kind != "auth" or params.get("allUsers") is None:
                raise
            params.pop("allUsers")
            jobs, token = [], None
            continue
        jobs.extend(one for one in answer.get("jobs") or [] if isinstance(one, dict))
        token = str(answer.get("nextPageToken") or "") or None
        if len(jobs) >= at_most or token is None:
            return jobs[:at_most], len(jobs) > at_most or token is not None


async def _jobs(session: BigquerySession) -> Listed:
    since = int((time.time() - 24 * 3600) * 1000)
    jobs, cut = await read_jobs(session, since, JOBS_SHOWN)
    rows = sorted((job_row(job) for job in jobs), key=lambda row: row[0] or "", reverse=True)
    notice = say("The newest {count} jobs of the last day", count=f"{JOBS_SHOWN:,}") if cut else None
    return Listed(JOB_COLUMNS, rows, notice, refresh_seconds=30)


async def _datasets(session: BigquerySession) -> Listed:
    found: list[tuple[str, str]] = []
    for project in await session.projects():
        try:
            listing = await session.datasets(project)
        except (AdapterError, Gone):
            continue
        found.extend(
            (project, str((item.get("datasetReference") or {}).get("datasetId") or "")) for item in listing.items
        )
    shown = found[:DATASETS_SHOWN]
    gate = asyncio.Semaphore(_AT_ONCE)

    async def described(project: str, dataset: str) -> Row:
        async with gate:
            body = await session.dataset(project, dataset) or {}
            try:
                tables = await session.call(
                    "GET", f"/projects/{project}/datasets/{dataset}/tables", params={"maxResults": 1}
                )
                count = _number(tables.get("totalItems"))
            except (AdapterError, Gone):
                count = None
        expiry = body.get("defaultTableExpirationMs")
        return [
            project,
            dataset,
            str(body.get("location") or "") or None,
            count,
            None if expiry is None else f"{int(expiry) / 86_400_000:g}",
            instant(body.get("creationTime")),
            instant(body.get("lastModifiedTime")),
            str(body.get("description") or "") or None,
        ]

    rows = list(await asyncio.gather(*(described(project, dataset) for project, dataset in shown)))
    notice = say("The first {count} datasets", count=f"{DATASETS_SHOWN:,}") if len(found) > DATASETS_SHOWN else None
    return Listed(DATASET_COLUMNS, rows, notice)


async def _locations(_session: BigquerySession) -> Listed:
    rows: list[Row] = [
        [location, say("Multi-region") if location in MULTI_REGIONS else say("Region")] for location in LOCATIONS
    ]
    return Listed(LOCATION_COLUMNS, rows)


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
    read: Callable[[BigquerySession], Awaitable[Listed]]

    # How its rows are laid out as cards, where they read better so (D543).
    card: CardLayout | None = None

    @property
    def node_id(self) -> str:
        return f"{SECTION_ID}/{self.key}"


REPORTS: tuple[SystemReport, ...] = (
    SystemReport(
        "jobs",
        N_("Jobs"),
        N_("The last day's jobs of the billing project: who ran what, how long, what it billed"),
        _jobs,
        card=RowCard(title=("kind", "state"), joiner=" · ", subtitle="user", code=("statement",)),
    ),
    SystemReport(
        "datasets",
        N_("Datasets"),
        N_("Every dataset of the shown projects, where it is kept and how many tables it holds"),
        _datasets,
        card=RowCard(title=("project", "dataset"), subtitle="description", opens=True),
    ),
    SystemReport(
        "locations",
        N_("Locations"),
        N_("BigQuery's regions and multi-regions"),
        _locations,
        card=RowCard(title=("location",), subtitle="kind", opens=True),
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


async def read_report(session: BigquerySession, node_id: str) -> Listed:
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
