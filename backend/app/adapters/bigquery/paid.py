"""What a connection that allows paid queries for convenience gains (D490).

Off by default. Each query here reads `INFORMATION_SCHEMA`, which bills at
least 10 MB (*checked*), and goes through the guard like any other (D484):
refused above the ceiling, and asked about above the question threshold —
where nobody can be asked, the free way is taken instead.

- the DDL BigQuery keeps for a table or a routine, in place of the one
  written here from `tables.get`;
- the reports Jobs, 30 days and Table storage;
- a search by column over every table of the connection's location.
"""

import time
from dataclasses import dataclass, field
from typing import Any

from app.adapters.bigquery.cost import billed, cost_text, judge
from app.adapters.bigquery.options import BigqueryAccount
from app.adapters.bigquery.reports import SECTION_ID, Listed, page
from app.adapters.bigquery.representations import TABLE_REPRESENTATION
from app.adapters.bigquery.session import BigquerySession, Gone, Parameters
from app.adapters.bigquery.types import cells, quoted
from app.adapters.catalog import ReportNode
from app.adapters.export import ExportCostQuestion, ExportRequest
from app.adapters.fetch import FetchColumn, FetchRequest, FetchResult, PageCost
from app.adapters.listed import listed_column
from app.adapters.protocol import AdapterError
from app.adapters.words import worded_titles
from app.core.translation import N_, say

PAID_LABEL = {"dataplayer": "paid"}
# Rows a paid report reads at most, and how long one read serves its filters.
REPORT_ROWS = 5_000
KEPT_SECONDS = 120.0
# Columns found by one search, at most.
COLUMN_CANDIDATES = 2_000


def allowed(session: BigquerySession) -> bool:
    options = session.options
    return isinstance(options, BigqueryAccount) and options.paid_conveniences


def region(session: BigquerySession) -> str:
    """`region-us`: the qualifier of a region's INFORMATION_SCHEMA views."""
    return f"region-{session.location.lower()}"


async def _priced(
    session: BigquerySession, sql: str, params: Parameters, location: str | None, accepted: int | None
) -> tuple[int, str | None]:
    """The bytes a query would bill, and the question to ask, if any."""
    estimate = await session.estimate(sql, params, location, PAID_LABEL)
    judged = judge(session.options, billed(estimate.bytes_processed, 1), accepted)
    return judged.bytes_billed, judged.question


async def _quietly(session: BigquerySession, sql: str, params: Parameters, location: str | None, rows: int) -> list[dict[str, Any]] | None:
    """A paid read nobody is asked about: only below the question threshold.

    Above it, or refused, it answers nothing and the free way is taken.
    """
    try:
        _, question = await _priced(session, sql, params, location, None)
        if question is not None:
            return None
        answer = await session.query(sql, params, rows=rows, location=location, labels=PAID_LABEL)
    except (AdapterError, Gone):
        return None
    return [{"schema": answer.schema, "row": row} for row in answer.rows]


_PAID_BY_ID: dict[str, PaidReport] = {}


def paid_report_for(node_id: str | None) -> PaidReport | None:
    return _PAID_BY_ID.get(node_id or "")


def _text(found: list[dict[str, Any]]) -> list[str | None]:
    return [cells(item["schema"], item["row"])[0] for item in found]


async def kept_table_ddl(session: BigquerySession, project: str, dataset: str, table: str, location: str | None) -> str | None:
    """The DDL BigQuery keeps for a table, or None to write it here."""
    sql = f"SELECT ddl FROM {quoted(project)}.{quoted(dataset)}.INFORMATION_SCHEMA.TABLES WHERE table_name = @name"  # noqa: S608 - names quoted, the table a parameter
    found = await _quietly(session, sql, {"name": ("STRING", table)}, location, 1)
    text = _text(found)[0] if found else None
    return text or None


async def kept_routine_ddl(session: BigquerySession, project: str, dataset: str, routine: str, location: str | None) -> str | None:
    sql = f"SELECT ddl FROM {quoted(project)}.{quoted(dataset)}.INFORMATION_SCHEMA.ROUTINES WHERE routine_name = @name"  # noqa: S608 - names quoted, the routine a parameter
    found = await _quietly(session, sql, {"name": ("STRING", routine)}, location, 1)
    text = _text(found)[0] if found else None
    return text or None


# What INFORMATION_SCHEMA calls a table's type, as `tables.get` does.
TABLE_TYPES = {
    "BASE TABLE": "TABLE",
    "VIEW": "VIEW",
    "MATERIALIZED VIEW": "MATERIALIZED_VIEW",
    "SNAPSHOT": "SNAPSHOT",
    "CLONE": "CLONE",
    "EXTERNAL": "EXTERNAL",
}


async def columns_matching(
    session: BigquerySession, words: tuple[str, ...]
) -> list[tuple[str, str, str, str, str]] | None:
    """(project, dataset, table, BigQuery's table type, column) of every column
    holding every word, in the billing project's region; None when it may not
    be asked quietly."""
    project = await session.billing_project()
    conditions = " AND ".join(f"STRPOS(LOWER(c.column_name), @w{index}) > 0" for index in range(len(words)))
    views = f"{quoted(project)}.{quoted(region(session))}.INFORMATION_SCHEMA"
    sql = (
        "SELECT c.table_catalog, c.table_schema, c.table_name, t.table_type, c.column_name "  # noqa: S608 - names quoted, the words parameters
        f"FROM {views}.COLUMNS AS c JOIN {views}.TABLES AS t "
        "USING (table_catalog, table_schema, table_name) "
        f"WHERE {conditions} LIMIT {COLUMN_CANDIDATES}"
    )
    params = {f"w{index}": ("STRING", word) for index, word in enumerate(words)}
    found = await _quietly(session, sql, params, session.location, COLUMN_CANDIDATES)
    if found is None:
        return None
    rows = [cells(item["schema"], item["row"]) for item in found]
    return [
        (str(row[0]), str(row[1]), str(row[2]), TABLE_TYPES.get(str(row[3]), "TABLE"), str(row[4])) for row in rows
    ]


@dataclass(frozen=True)
class PaidReport:
    key: str
    title: str
    description: str
    statement: str
    columns: list[FetchColumn]

    @property
    def node_id(self) -> str:
        return f"{SECTION_ID}/{self.key}"


def _jobs_statement() -> str:
    return (
        "SELECT FORMAT_TIMESTAMP('%Y-%m-%dT%H:%M:%E6SZ', creation_time) AS created, job_type AS kind, state, "  # noqa: S608 - written here; the names are filled in quoted, the limit an integer
        "user_email AS user, statement_type AS statement, "
        "TIMESTAMP_DIFF(end_time, start_time, MILLISECOND) / 1000 AS seconds, "
        "total_bytes_processed AS bytes_processed, total_bytes_billed AS bytes_billed, "
        "total_slot_ms AS slot_ms, cache_hit AS cache, error_result.message AS error, job_id AS id "
        "FROM {project}.{region}.INFORMATION_SCHEMA.JOBS_BY_PROJECT "
        "WHERE creation_time > TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 30 DAY) "
        f"ORDER BY creation_time DESC LIMIT {REPORT_ROWS}"
    )


def _storage_statement() -> str:
    return (
        "SELECT table_schema AS dataset, table_name AS `table`, total_rows AS `rows`, "  # noqa: S608 - written here; the names are filled in quoted, the limit an integer
        "total_logical_bytes AS logical_bytes, active_logical_bytes AS active_bytes, "
        "long_term_logical_bytes AS long_term_bytes, total_physical_bytes AS physical_bytes, "
        "FORMAT_TIMESTAMP('%Y-%m-%dT%H:%M:%E6SZ', storage_last_modified_time) AS modified "
        "FROM {project}.{region}.INFORMATION_SCHEMA.TABLE_STORAGE "
        f"ORDER BY total_logical_bytes DESC LIMIT {REPORT_ROWS}"
    )


PAID_REPORTS: tuple[PaidReport, ...] = (
    PaidReport(
        "jobs-30-days",
        N_("Jobs, 30 days"),
        N_("Every job of the billing project's location in the last 30 days; each read bills at least 10 MB"),
        _jobs_statement(),
        [
            listed_column("created", "datetime"),
            listed_column("kind", "string", nullable=True),
            listed_column("state", "string", nullable=True),
            listed_column("user", "string", nullable=True),
            listed_column("statement", "string", nullable=True),
            listed_column("seconds", "number", nullable=True),
            listed_column("bytes_processed", "number", nullable=True),
            listed_column("bytes_billed", "number", nullable=True),
            listed_column("slot_ms", "number", nullable=True),
            listed_column("cache", "boolean", nullable=True),
            listed_column("error", "string", nullable=True),
            listed_column("id", "string"),
        ],
    ),
    PaidReport(
        "table-storage",
        N_("Table storage"),
        N_("Rows and bytes of every table in the billing project's location; each read bills at least 10 MB"),
        _storage_statement(),
        [
            listed_column("dataset", "string"),
            listed_column("table", "string"),
            listed_column("rows", "number", nullable=True),
            listed_column("logical_bytes", "number", nullable=True),
            listed_column("active_bytes", "number", nullable=True),
            listed_column("long_term_bytes", "number", nullable=True),
            listed_column("physical_bytes", "number", nullable=True),
            listed_column("modified", "datetime", nullable=True),
        ],
    ),
)


_PAID_BY_ID.update({report.node_id: report for report in PAID_REPORTS})


def paid_report_node(report: PaidReport) -> ReportNode:
    return ReportNode(
        id=report.node_id,
        name=say(report.title),
        description=say(report.description),
        has_children=False,
        representations=worded_titles([TABLE_REPRESENTATION]),
    )


@dataclass
class _Kept:
    at: float
    rows: list[list[str | None]]
    note: str


@dataclass
class PaidReports:
    """Reads a paid report once and narrows that read for a while (D490).

    Another filter or order on a report is not another bill: the rows read
    serve them for two minutes.
    """

    session: BigquerySession
    _kept: dict[str, _Kept] = field(default_factory=dict)

    async def statement(self, report: PaidReport) -> str:
        project = await self.session.billing_project()
        return report.statement.format(project=quoted(project), region=quoted(region(self.session)))

    async def export(self, report: PaidReport, request: ExportRequest) -> Listed:
        """The report's rows for a download, asked about first like any (D490)."""
        rows, cost = await self.read(report, FetchRequest(node_id=report.node_id, limit=1, spend_bytes=request.spend_bytes))
        if rows is None:
            raise ExportCostQuestion(cost.question or "", cost.bytes)
        return Listed(report.columns, rows)

    async def read(self, report: PaidReport, request: FetchRequest) -> tuple[list[list[str | None]] | None, PageCost]:
        kept = self._kept.get(report.key)
        if kept is not None and time.monotonic() - kept.at < KEPT_SECONDS:
            return kept.rows, PageCost(bytes=0, note=kept.note)
        sql = await self.statement(report)
        location = self.session.location
        spent, question = await _priced(self.session, sql, {}, location, request.spend_bytes)
        if question is not None:
            return None, PageCost(bytes=spent, question=question)
        answer = await self.session.query(sql, {}, rows=REPORT_ROWS, location=location, labels=PAID_LABEL)
        rows = [cells(answer.schema, row) for row in answer.rows]
        note = (
            say("Read by a query; BigQuery answered from its cache, at no cost")
            if answer.cache_hit
            else say("Read by a query that billed {cost}", cost=cost_text(self.session.options, answer.bytes_billed))
        )
        self._kept[report.key] = _Kept(time.monotonic(), rows, note)
        return rows, PageCost(bytes=answer.bytes_billed, note=note)


def paid_page(report: PaidReport, request: FetchRequest, rows: list[list[str | None]] | None, cost: PageCost) -> FetchResult:
    if rows is None:
        result = page(FetchRequest(node_id=request.node_id, limit=1), Listed(report.columns, []))
        return result.model_copy(update={"rows": [], "has_more": False, "cost": cost})
    return page(request, Listed(report.columns, rows)).model_copy(update={"cost": cost})
