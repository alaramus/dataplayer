"""Running GoogleSQL somebody wrote, priced first (D485, D484).

Read and Auto-commit only. A read is guarded twice: the classifier admits
only reads, and each statement's dry run must answer `SELECT`, since BigQuery
has no read-only transaction to hold one to. In Auto-commit a run of several
statements that change rows is one script job between `BEGIN TRANSACTION`
and `COMMIT TRANSACTION`, so Google undoes all of it when one fails
(checked); a structure change or a statement nothing classifies runs alone,
because DDL is refused inside a transaction (checked). Every other run is a
job per statement.

Before anything runs, every statement is priced by a dry run. Above the
connection's ceiling the run is refused; above the question threshold it runs
only when the person accepted at least that much (`QueryRequest.spend_bytes`),
which the console asks through `estimate`. Every real job carries the ceiling
as `maximumBytesBilled`, an id made here so Stop can cancel it, and a label.

A parameter is `@name` and travels as a STRING; a statement casts it where it
needs another type, `CAST(@id AS INT64)`.
"""

import re
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

lazy from sqlglot import exp

from app.adapters.bigquery.cost import RUN_QUESTION, billed, cost_text, judge
from app.adapters.bigquery.ids import dataset_id, project_id, table_id
from app.adapters.bigquery.session import (
    BigquerySession,
    Estimate,
    Gone,
    Job,
    Parameters,
    job_error,
)
from app.adapters.bigquery.statements import parse, prepare
from app.adapters.bigquery.types import cells, column_type
from app.adapters.protocol import AdapterError
from app.adapters.query import (
    CHANGING,
    MaterialisedResult,
    ParameterValue,
    PreparedScript,
    PreparedStatement,
    QueryCost,
    QueryCostRequest,
    QueryDiagnostic,
    QueryEvent,
    QueryLimits,
    QueryNotice,
    QueryProfile,
    QueryRequest,
    ResultColumn,
    SchemaEffect,
    StatementFinished,
    StatementStarted,
    StatementStatus,
)
from app.core.translation import say

DEFAULT_TIMEOUT_SECONDS = 60
MAX_TIMEOUT_SECONDS = 600
MAX_MESSAGE_CHARS = 500
LABEL = "console"

_ADMITTED: dict[str, frozenset[str]] = {
    "read": frozenset({"read"}),
    "auto_commit": frozenset({"read", "dml", "ddl", "unknown"}),
}
# What runs alone: DDL cannot run in a transaction, and nothing says what an
# unclassified statement does (D383).
_ALONE = frozenset({"ddl", "unknown"})

_CATEGORIES: dict[str, str] = {
    "notFound": "missing_object",
    "accessDenied": "permission",
    "stopped": "cancelled",
    "bytesBilledLimitExceeded": "resource",
    "resourcesExceeded": "resource",
    "responseTooLarge": "resource",
    "quotaExceeded": "resource",
    "rateLimitExceeded": "resource",
    "timeout": "timeout",
}
_UNSAFE = {ord(char): " " for char in ("\r", "\n", "\t", "\x00")}
_TRANSACTION_TYPES = frozenset({"BEGIN_TRANSACTION", "COMMIT_TRANSACTION", "ROLLBACK_TRANSACTION"})
# Google says where in the text: `… at [3:14]`.
_WHERE = re.compile(r"\s*at \[(\d+):(\d+)\]\s*$")


def values_of(parameters: list[ParameterValue], statement_parameters: list[str]) -> Parameters:
    """Each parameter the text names, as a STRING; NULL is a value left out."""
    given = {parameter.name: parameter.value for parameter in parameters}
    return {name: ("STRING", given[name]) for name in statement_parameters if name in given}


def _offset(text: str, line: int, column: int) -> int | None:
    lines = text.split("\n")
    if line < 1 or line > len(lines):
        return None
    return sum(len(one) + 1 for one in lines[: line - 1]) + max(column - 1, 0)


def diagnostic_of(reason: str, message: str, text: str | None = None) -> QueryDiagnostic:
    """Google's failure as the console shows it (D64).

    Its message is about the SQL a person wrote and names no secret, so it is
    shown, cut; where it says a line and a column, that is the position.
    """
    category = _CATEGORIES.get(reason, "unknown")
    found = _WHERE.search(message)
    position = None
    if found is not None:
        message = message[: found.start()]
        if text is not None:
            position = _offset(text, int(found.group(1)), int(found.group(2)))
    if category == "unknown" and (reason == "invalidQuery" or message.startswith("Syntax error")):
        category = "syntax" if "Syntax error" in message else "data"
    if category == "cancelled":
        message = say("Cancelled")
    shown = message.translate(_UNSAFE).strip()[:MAX_MESSAGE_CHARS] or say("The statement could not be run")
    return QueryDiagnostic(
        code=reason or "unknown",
        category=category,  # type: ignore[arg-type]  # the table above holds the union's members
        message=shown,
        position=position,
    )


def _within(diagnostic: QueryDiagnostic, start: int, length: int) -> QueryDiagnostic:
    """A position in the script, as a position in the statement it fell in."""
    if diagnostic.position is None:
        return diagnostic
    position = diagnostic.position - start
    return diagnostic.model_copy(update={"position": position if 0 <= position <= length else None})


def effect_of(statement: PreparedStatement, project: str) -> SchemaEffect:
    """What a structure change means for the catalog on screen (D66)."""
    node = parse(statement.text)
    if isinstance(node, (exp.Create, exp.Drop)) and str(node.args.get("kind") or "").upper() == "SCHEMA":
        table = node.find(exp.Table)
        where = (table.db or project) if table is not None else project
        return SchemaEffect(reload_node_ids=[project_id(where)])
    tables = [] if node is None else list(node.find_all(exp.Table))
    if not tables or not tables[0].db:
        return SchemaEffect(scope="connection")
    table = tables[0]
    owner = table.catalog or project
    if isinstance(node, (exp.Alter, exp.TruncateTable)):
        return SchemaEffect(relation_node_ids=[table_id(owner, table.db, table.name)])
    return SchemaEffect(reload_node_ids=[dataset_id(owner, table.db)])


@dataclass
class Priced:
    """A run's statements, each with its dry run, and what they would bill."""

    estimates: dict[int, Estimate]
    bytes: int
    failed: tuple[int, QueryDiagnostic] | None = None


async def price(session: BigquerySession, script: PreparedScript, parameters: list[ParameterValue]) -> Priced:
    """A dry run of every statement, which is free (D484)."""
    estimates: dict[int, Estimate] = {}
    total = 0
    for statement in script.statements:
        if statement.refused is not None or statement.kind in ("transaction", "session", "explain"):
            continue
        try:
            found = await session.estimate(statement.text, values_of(parameters, statement.parameters))
        except AdapterError as failure:
            if failure.error_kind != "config":
                raise
            return Priced(estimates, total, (statement.ordinal, diagnostic_of("invalidQuery", failure.message, statement.text)))
        except Gone as gone:
            return Priced(estimates, total, (statement.ordinal, diagnostic_of("notFound", str(gone), statement.text)))
        estimates[statement.ordinal] = found
        total += billed(found.bytes_processed, 1)
    return Priced(estimates, total)


def _notice(session: BigquerySession, job: Job, body: dict[str, Any]) -> QueryNotice:
    """The run's line: the job, what it billed, its slot time, the cache (D485)."""
    stats = (body.get("statistics") or {}).get("query") or {}
    if stats.get("cacheHit") is True:
        said = say("Job {job}; BigQuery answered from its cache, at no cost", job=job.id)
    else:
        said = say(
            "Job {job}; billed {cost}, slot time {slots} ms",
            job=job.id,
            cost=cost_text(session.options, int(stats.get("totalBytesBilled") or 0)),
            slots=str(stats.get("totalSlotMs") or 0),
        )
    return QueryNotice(severity="INFO", message=said)


class ResultTooLarge(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class BigqueryExecution:
    def __init__(self, session: BigquerySession, request: QueryRequest) -> None:
        self._session = session
        self._request = request
        self._job: Job | None = None
        self._cancelled = False
        self._run_bytes = 0
        self._run_results = 0

    def events(self) -> AsyncIterator[QueryEvent]:
        return self._run()

    async def cancel(self) -> None:
        """Cancel the job this run is waiting on; it reports the outcome (D64)."""
        self._cancelled = True
        if self._job is not None:
            await self._session.cancel_job(self._job)

    def _admission(self, script: PreparedScript) -> tuple[int, QueryDiagnostic] | None:
        mode = self._request.mode
        many = len(script.statements) > 1
        for statement in script.statements:
            if statement.kind not in _ADMITTED.get(mode, frozenset()) or statement.refused is not None:
                message = statement.refused or (
                    say("A {kind} statement cannot run in a read", kind=statement.kind)
                    if mode == "read"
                    else say("A {kind} statement is not run here", kind=statement.kind)
                )
                return statement.ordinal, QueryDiagnostic(code="dp_not_admitted", category="read_only", message=message)
            if many and statement.kind in _ALONE:
                return statement.ordinal, QueryDiagnostic(
                    code="dp_not_admitted",
                    category="read_only",
                    message=say(
                        "BigQuery cannot change structure inside a transaction, "
                        "so this statement cannot share a run; run it on its own"
                    ),
                )
        return None

    def _cost_refusal(self, priced: Priced) -> QueryDiagnostic | None:
        try:
            judged = judge(self._session.options, priced.bytes, self._request.spend_bytes, RUN_QUESTION)
        except AdapterError as refusal:
            return QueryDiagnostic(code="dp_cost", category="resource", message=refusal.message)
        if judged.question is None:
            return None
        return QueryDiagnostic(
            code="dp_cost",
            category="resource",
            message=judged.question + " " + say("Run it again and accept the cost."),
        )

    async def _run(self) -> AsyncIterator[QueryEvent]:
        script = prepare(self._request.text)
        statements = script.statements
        refused = self._admission(script)
        if refused is None:
            priced = await price(self._session, script, self._request.parameters)
            refused = priced.failed
            if refused is None:
                cost = self._cost_refusal(priced)
                if cost is not None:
                    refused = (statements[0].ordinal, cost)
                elif self._request.mode == "read":
                    for statement in statements:
                        kind = priced.estimates[statement.ordinal].statement_type
                        # Google always names it; the emulator does not (D489).
                        if kind and kind != "SELECT":
                            refused = (
                                statement.ordinal,
                                QueryDiagnostic(
                                    code="dp_not_admitted",
                                    category="read_only",
                                    message=say("BigQuery says this is a {kind}, which a read does not run", kind=kind),
                                ),
                            )
                            break
        if refused is not None:
            ordinal, diagnostic = refused
            for statement in statements:
                if statement.ordinal == ordinal:
                    yield StatementFinished(ordinal=ordinal, status="failed", duration_ms=0, diagnostic=diagnostic)
                else:
                    yield StatementFinished(ordinal=statement.ordinal, status="not_run", duration_ms=0)
            return
        changes = [statement for statement in statements if statement.kind in CHANGING]
        if self._request.mode == "auto_commit" and len(statements) > 1 and changes:
            async for event in self._script(statements, priced):
                yield event
            return
        deadline_all = time.monotonic() + self._request.limits.script_timeout_seconds
        stopped = False
        for statement in statements:
            if stopped:
                yield StatementFinished(ordinal=statement.ordinal, status="not_run", duration_ms=0)
                continue
            if self._cancelled:
                yield StatementFinished(ordinal=statement.ordinal, status="cancelled", duration_ms=0)
                stopped = True
                continue
            if time.monotonic() > deadline_all:
                yield StatementFinished(ordinal=statement.ordinal, status="timed_out", duration_ms=0)
                stopped = True
                continue
            yield StatementStarted(ordinal=statement.ordinal)
            location = priced.estimates[statement.ordinal].location
            finished = await self._one(statement, location)
            yield finished
            stopped = finished.status != "succeeded"

    async def _start(
        self, text: str, parameters: Parameters, location: str | None, began: float
    ) -> tuple[Job, dict[str, Any]] | StatementFinished:
        """A job inserted and waited for, or what stopped it."""
        limits = self._request.limits
        try:
            job, _ = await self._session.insert_job(text, parameters, location=location, job_label=LABEL)
        except AdapterError as failure:
            if failure.error_kind != "config":
                raise
            return StatementFinished(
                ordinal=-1, status="failed", duration_ms=self._since(began),
                diagnostic=diagnostic_of("invalidQuery", failure.message, text),
            )
        self._job = job
        if self._cancelled:
            await self._session.cancel_job(job)
        try:
            body = await self._session.finished(job, deadline=began + limits.statement_timeout_seconds)
            if body is None:
                await self._session.cancel_job(job)
                return StatementFinished(
                    ordinal=-1, status="timed_out", duration_ms=self._since(began),
                    diagnostic=QueryDiagnostic(code="timeout", category="timeout", message=say("The statement ran out of time")),
                )
        finally:
            self._job = None
        return job, body

    async def _one(self, statement: PreparedStatement, location: str | None) -> StatementFinished:
        began = time.monotonic()
        started = await self._start(
            statement.text, values_of(self._request.parameters, statement.parameters), location, began
        )
        if isinstance(started, StatementFinished):
            return started.model_copy(update={"ordinal": statement.ordinal})
        job, body = started
        return await self._finished(statement, job, body, began, statement.text)

    async def _finished(
        self, statement: PreparedStatement, job: Job, body: dict[str, Any], began: float, text: str
    ) -> StatementFinished:
        error = job_error(body)
        notices = [_notice(self._session, job, body)]
        if error is not None:
            diagnostic = diagnostic_of(*error, text)
            status: StatementStatus = "cancelled" if diagnostic.category == "cancelled" else "failed"
            return StatementFinished(
                ordinal=statement.ordinal, status=status, duration_ms=self._since(began),
                diagnostic=diagnostic, notices=notices,
            )
        stats = (body.get("statistics") or {}).get("query") or {}
        kind = str(stats.get("statementType") or "")
        result: MaterialisedResult | None = None
        try:
            if kind == "SELECT" or (kind == "" and statement.kind == "read"):
                result = await self._materialise(job)
        except ResultTooLarge as refusal:
            return StatementFinished(
                ordinal=statement.ordinal, status="succeeded", duration_ms=self._since(began),
                command_tag=kind or None, notices=notices,
                diagnostic=QueryDiagnostic(code="result_too_large", category="resource", message=refusal.message),
            )
        affected = stats.get("numDmlAffectedRows")
        effect: SchemaEffect | None = None
        if statement.kind == "ddl":
            effect = effect_of(statement, await self._session.billing_project())
        elif statement.kind == "unknown":
            # Nothing says what it changed, so anything may have (D383).
            effect = SchemaEffect(scope="connection")
        return StatementFinished(
            ordinal=statement.ordinal,
            status="succeeded",
            duration_ms=self._since(began),
            command_tag=kind or None,
            row_count=None if result is None else len(result.rows),
            affected_rows=None if affected is None else int(affected),
            result=result,
            notices=notices,
            effect=effect,
        )

    async def _script(self, statements: list[PreparedStatement], priced: Priced) -> AsyncIterator[QueryEvent]:
        """Several changes as one script job in one transaction (D485).

        Its children are the jobs of its statements in order, BEGIN first;
        after a failure the next child is Google's own ROLLBACK, so nothing
        after the failed statement is read as one of them (checked).
        """
        began = time.monotonic()
        names: list[str] = []
        for statement in statements:
            names.extend(name for name in statement.parameters if name not in names)
        head = "BEGIN TRANSACTION;\n"
        # Where each statement starts in the script, for Google's [line:column].
        starts: list[int] = []
        script = head
        for piece in statements:
            starts.append(len(script))
            script += piece.text + ";\n"
        script += "COMMIT TRANSACTION;"
        location = next((one.location for one in priced.estimates.values() if one.location), None)
        yield StatementStarted(ordinal=statements[0].ordinal)
        started = await self._start(script, values_of(self._request.parameters, names), location, began)
        if isinstance(started, StatementFinished):
            yield started.model_copy(update={"ordinal": statements[0].ordinal})
            for statement in statements[1:]:
                yield StatementFinished(ordinal=statement.ordinal, status="not_run", duration_ms=0)
            return
        job, body = started
        failed = job_error(body)
        children = [
            child
            for child in (await self._session.children(job))
            if str(((child.get("statistics") or {}).get("query") or {}).get("statementType") or "")
            not in _TRANSACTION_TYPES
        ]
        undone = QueryNotice(
            severity="WARNING", message=say("Undone: the run failed and its transaction was rolled back")
        )
        blamed = False
        for index, statement in enumerate(statements):
            if index > 0:
                yield StatementStarted(ordinal=statement.ordinal)
            child = children[index] if index < len(children) and not blamed else None
            if child is None:
                if failed is not None and not blamed:
                    blamed = True
                    yield StatementFinished(
                        ordinal=statement.ordinal,
                        status="failed",
                        duration_ms=self._since(began),
                        diagnostic=_within(diagnostic_of(*failed, script), starts[index], len(statement.text)),
                    )
                else:
                    yield StatementFinished(ordinal=statement.ordinal, status="not_run", duration_ms=0)
                continue
            reference = child.get("jobReference") or {}
            one = await self._finished(
                statement,
                Job(id=str(reference.get("jobId") or ""), location=str(reference.get("location") or job.location)),
                child,
                began,
                script,
            )
            if one.diagnostic is not None and one.status == "failed":
                blamed = True
                one = one.model_copy(update={"diagnostic": _within(one.diagnostic, starts[index], len(statement.text))})
            elif failed is not None:
                one = one.model_copy(update={"notices": [*one.notices, undone]})
            yield one

    async def _materialise(self, job: Job) -> MaterialisedResult:
        """Every row once, within the ceilings D64 states."""
        limits: QueryLimits = self._request.limits
        schema, found, truncated = await self._session.job_rows(job.id, job.location, rows=limits.max_result_rows)
        columns = [
            ResultColumn(id=str(position), name=str(field.get("name") or ""), type=column_type(field))
            for position, field in enumerate(schema)
        ]
        rows: list[list[str | None]] = []
        used = 0
        for raw in found:
            row = cells(schema, raw)
            for column, cell in zip(columns, row, strict=False):
                size = 0 if cell is None else len(cell.encode())
                if size > limits.max_cell_bytes:
                    raise ResultTooLarge(say("A value in {column} is larger than one cell may be", column=column.name))
                used += size
                if used > limits.max_result_bytes:
                    raise ResultTooLarge(say("This result is larger than one result may be"))
            rows.append(row)
        self._run_bytes += used
        self._run_results += 1
        if self._run_results > limits.max_run_results:
            raise ResultTooLarge(say("This run produced more results than one run may hold"))
        if self._run_bytes > limits.max_run_bytes:
            raise ResultTooLarge(say("This run produced more data than one run may hold"))
        return MaterialisedResult(columns=columns, rows=rows, truncated=truncated, bytes_used=used)

    @staticmethod
    def _since(began: float) -> int:
        return int((time.monotonic() - began) * 1000)


class BigqueryQuery:
    """BigQuery as a source that accepts complete GoogleSQL (D485)."""

    def __init__(self, session: BigquerySession) -> None:
        self._session = session

    def profile(self) -> QueryProfile:
        return QueryProfile(
            dialect="bigquery",
            parameter_syntax="named_at",
            # No manual transaction: it would need a BigQuery session held
            # across jobs, which is a later decision (D485).
            statement_modes=["read", "auto_commit"],
            # The account's IAM role stands behind every run (D383).
            runs_unclassified=True,
            supports_cancel=True,
            default_timeout_seconds=DEFAULT_TIMEOUT_SECONDS,
            max_timeout_seconds=MAX_TIMEOUT_SECONDS,
        )

    def prepare(self, text: str) -> PreparedScript:
        return prepare(text)

    def open(self, request: QueryRequest) -> BigqueryExecution:
        return BigqueryExecution(self._session, request)

    async def estimate(self, request: QueryCostRequest) -> QueryCost:
        """What a run would bill and what to ask, by free dry runs (D484)."""
        script = prepare(request.text)
        priced = await price(self._session, script, request.parameters)
        if priced.failed is not None:
            # The run itself says why, at the statement it is about.
            return QueryCost(bytes=priced.bytes)
        try:
            judged = judge(self._session.options, priced.bytes, None, RUN_QUESTION)
        except AdapterError as refusal:
            return QueryCost(bytes=priced.bytes, refusal=refusal.message)
        return QueryCost(bytes=judged.bytes_billed, question=judged.question)
