"""Running SQL somebody wrote in the Spanner console (D531).

The console runs in one database: the one the connection names, or the only
one there is. A run has a Spanner session of its own, deleted when the run
ends, so that Stop can end it: deleting the session cancels its statement.

- A read runs in a strong read-only transaction.
- DML runs in a read-write transaction begun with its first statement;
  Auto-commit commits when every statement succeeded and rolls back
  otherwise, so a run is all or nothing. Spanner refuses DML outside one.
- DDL is `updateDatabaseDdl`, consecutive statements in one call; it cannot
  be held in a transaction, so a run that changes structure changes nothing
  else.
"""

import asyncio
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

from app.adapters.protocol import AdapterError
from app.adapters.query import (
    MaterialisedResult,
    ParameterValue,
    PreparedStatement,
    QueryDiagnostic,
    QueryEvent,
    QueryLimits,
    QueryProfile,
    QueryRehearsal,
    QueryRequest,
    RehearsedStatement,
    ResultColumn,
    SchemaEffect,
    StatementFinished,
    StatementStarted,
    StatementStatus,
    TransactionContext,
    TransactionState,
)
from app.adapters.relation import ColumnType, TypeCategory
from app.adapters.spanner.catalog import short_name
from app.adapters.spanner.ids import database_id
from app.adapters.spanner.session import (
    Gone,
    ResultSet,
    SpannerSession,
    Transaction,
    result_of,
)
from app.adapters.spanner.sql import Dialect
from app.adapters.spanner.statements import positional, prepare
from app.adapters.spanner.types import cell
from app.core.translation import say

DEFAULT_TIMEOUT_SECONDS = 30
MAX_TIMEOUT_SECONDS = 600

_CATEGORIES: dict[str, TypeCategory] = {
    "INT64": "number",
    "FLOAT64": "number",
    "FLOAT32": "number",
    "NUMERIC": "number",
    "BOOL": "boolean",
    "STRING": "string",
    "BYTES": "binary",
    "DATE": "datetime",
    "TIMESTAMP": "datetime",
    "JSON": "json",
    "UUID": "uuid",
    "INTERVAL": "string",
    "ARRAY": "array",
    "STRUCT": "json",
}

_ADMITTED: dict[str, frozenset[str]] = {
    "read": frozenset({"read"}),
    "auto_commit": frozenset({"read", "dml", "ddl"}),
    "manual": frozenset({"read", "dml"}),
}

# Spanner's status words, as the categories a failure is shown under (D64).
_STATUS_CATEGORIES = {
    "INVALID_ARGUMENT": "syntax",
    "NOT_FOUND": "missing_object",
    "ALREADY_EXISTS": "data",
    "FAILED_PRECONDITION": "data",
    "OUT_OF_RANGE": "data",
    "PERMISSION_DENIED": "permission",
    "DEADLINE_EXCEEDED": "timeout",
    "CANCELLED": "cancelled",
    "RESOURCE_EXHAUSTED": "resource",
}


def type_sql(type_: dict[str, Any]) -> str:
    code = str(type_.get("code") or "")
    if code == "ARRAY":
        return f"ARRAY<{type_sql(type_.get('arrayElementType') or {})}>"
    if code == "STRUCT":
        fields = (type_.get("structType") or {}).get("fields") or []
        inner = ", ".join(f"{one.get('name') or ''} {type_sql(one.get('type') or {})}".strip() for one in fields)
        return f"STRUCT<{inner}>"
    return code


def result_type(type_: dict[str, Any]) -> ColumnType:
    code = str(type_.get("code") or "")
    return ColumnType(sql=type_sql(type_), category=_CATEGORIES.get(code, "other"))


@dataclass(frozen=True)
class ConsoleDatabase:
    instance: str
    database: str
    dialect: Dialect


async def console_database(session: SpannerSession) -> ConsoleDatabase:
    """The database the console runs in: the connection's, or the only one."""
    options = session.options
    instances = [short_name(str(item.get("name") or "")) for item in await session.instances()]
    if options.database:
        for instance in instances:
            if await session.database(instance, options.database) is not None:
                dialect = Dialect.of(await session.dialect(instance, options.database))
                return ConsoleDatabase(instance, options.database, dialect)
        raise AdapterError(
            "config", say('The connection\'s console database "{name}" is not there', name=options.database)
        )
    found: list[tuple[str, str]] = []
    for instance in instances:
        for item in await session.databases(instance):
            found.append((instance, short_name(str(item.get("name") or ""))))
            if len(found) > 1:
                raise AdapterError(
                    "config",
                    say("Name the database the console runs in, in the connection: this project has several"),
                )
    if not found:
        raise AdapterError("config", say("This project has no Spanner database for the console to run in"))
    instance, database = found[0]
    return ConsoleDatabase(instance, database, Dialect.of(await session.dialect(instance, database)))


def bound(statement: PreparedStatement, parameters: list[ParameterValue], dialect: Dialect) -> tuple[str, dict[str, Any]]:
    """The text to send and its parameters: `@name` as `$n` in PostgreSQL.

    Values go without a type: Spanner infers each from where it stands
    (checked), so `WHERE id = @id` takes the text `1` as an INT64.
    """
    given = {parameter.name: parameter.value for parameter in parameters}
    missing = [name for name in statement.parameters if name not in given]
    if missing:
        raise ValueError(say("No value was given for {name}", name="@" + missing[0]))
    if dialect.postgres:
        text, order = positional(statement.text)
        return text, {f"p{index + 1}": given[name] for index, name in enumerate(order)}
    return statement.text, {name: given[name] for name in statement.parameters}


def diagnostic_of(failure: AdapterError) -> QueryDiagnostic:
    category = "unknown"
    if failure.error_kind == "auth":
        category = "permission"
    elif failure.error_kind == "timeout":
        category = "timeout"
    elif failure.error_kind == "config":
        category = "syntax"
    return QueryDiagnostic(code=failure.error_kind, category=category, message=failure.message)  # type: ignore[arg-type]  # the four above are the union's members


class ResultTooLarge(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


@dataclass
class _Tally:
    bytes: int = 0
    results: int = 0


def materialise(answer: ResultSet, limits: QueryLimits, tally: _Tally) -> MaterialisedResult:
    """Every row once, within the ceilings D64 states."""
    columns = [
        ResultColumn(id=str(index), name=str(field.get("name") or ""), type=result_type(field.get("type") or {}))
        for index, field in enumerate(answer.fields)
    ]
    rows: list[list[str | None]] = []
    used = 0
    truncated = len(answer.rows) > limits.max_result_rows
    for raw in answer.rows[: limits.max_result_rows]:
        row: list[str | None] = []
        for index, field in enumerate(answer.fields):
            value = cell(field.get("type") or {}, raw[index] if index < len(raw) else None)
            size = 0 if value is None else len(value.encode())
            if size > limits.max_cell_bytes:
                raise ResultTooLarge(say("A value in {column} is larger than one cell may be", column=columns[index].name))
            used += size
            if used > limits.max_result_bytes:
                raise ResultTooLarge(say("This result is larger than one result may be"))
            row.append(value)
        rows.append(row)
    tally.bytes += used
    tally.results += 1
    if tally.results > limits.max_run_results:
        raise ResultTooLarge(say("This run produced more results than one run may hold"))
    if tally.bytes > limits.max_run_bytes:
        raise ResultTooLarge(say("This run produced more data than one run may hold"))
    return MaterialisedResult(columns=columns, rows=rows, truncated=truncated, bytes_used=used)


def _refusal(code: str, message: str) -> QueryDiagnostic:
    return QueryDiagnostic(code=code, category="read_only", message=message)


@dataclass
class Ran:
    """What one run did, for a held transaction to add up (D66)."""

    mutating: int = 0
    affected: int = 0
    failed: bool = False


class SpannerExecution:
    """One run: its statements in order on a session of its own."""

    def __init__(
        self,
        session: SpannerSession,
        request: QueryRequest,
        held: SpannerTransaction | None = None,
    ) -> None:
        self._session = session
        self._request = request
        self._held = held
        self._cancelled = False
        self._session_name: str | None = None
        self._tally = _Tally()
        self.ran = Ran()

    def events(self) -> AsyncIterator[QueryEvent]:
        return self._run()

    async def cancel(self) -> None:
        """Deleting the run's session cancels what it is running."""
        self._cancelled = True
        if self._held is None and self._session_name is not None:
            await self._session.delete_session(self._session_name)

    async def _run(self) -> AsyncIterator[QueryEvent]:
        script = prepare(self._request.text)
        statements = script.statements
        target = self._held.database if self._held is not None else await console_database(self._session)
        mode = self._request.mode
        changes_structure = any(statement.kind == "ddl" for statement in statements)
        mixed = changes_structure and any(statement.kind != "ddl" for statement in statements)
        transaction: Transaction | None = None
        if self._held is not None:
            transaction = self._held.transaction
            self._session_name = self._held.session_name
        else:
            self._session_name = await self._session.new_session(target.instance, target.database)
            if mode == "auto_commit" and any(statement.kind == "dml" for statement in statements):
                transaction = Transaction(self._session, target.instance, target.database, self._session_name)
        started = time.monotonic()
        stopped = False
        succeeded = True
        try:
            pending_ddl: list[PreparedStatement] = []
            for index, statement in enumerate(statements):
                if stopped:
                    yield StatementFinished(ordinal=statement.ordinal, status="not_run", duration_ms=0)
                    continue
                if self._cancelled:
                    yield StatementFinished(ordinal=statement.ordinal, status="cancelled", duration_ms=0)
                    stopped = succeeded = False
                    continue
                if time.monotonic() - started > self._request.limits.script_timeout_seconds:
                    yield StatementFinished(ordinal=statement.ordinal, status="timed_out", duration_ms=0)
                    stopped = succeeded = False
                    continue
                refused = self._refused(statement, mixed)
                if refused is not None:
                    yield StatementStarted(ordinal=statement.ordinal)
                    yield StatementFinished(ordinal=statement.ordinal, status="failed", duration_ms=0, diagnostic=refused)
                    stopped, succeeded = True, False
                    continue
                if statement.kind == "ddl":
                    # Consecutive DDL goes to Spanner as one batch.
                    pending_ddl.append(statement)
                    following = statements[index + 1] if index + 1 < len(statements) else None
                    if following is not None and following.kind == "ddl":
                        continue
                    async for event in self._ddl(target, pending_ddl):
                        yield event
                        if isinstance(event, StatementFinished) and event.status != "succeeded":
                            stopped, succeeded = True, False
                    pending_ddl = []
                    continue
                yield StatementStarted(ordinal=statement.ordinal)
                finished = await self._one(statement, target, transaction)
                yield finished
                if finished.status != "succeeded":
                    stopped, succeeded = True, False
            if self._held is None and transaction is not None:
                if succeeded:
                    await transaction.commit()
                else:
                    await transaction.rollback()
            if self._held is not None and not succeeded:
                self.ran.failed = True
        finally:
            if self._held is None and self._session_name is not None:
                if transaction is not None and not transaction.finished:
                    await transaction.rollback()
                await self._session.delete_session(self._session_name)

    def _refused(self, statement: PreparedStatement, mixed: bool) -> QueryDiagnostic | None:
        if statement.refused is not None:
            return _refusal("dp_not_admitted", statement.refused)
        mode = self._request.mode
        if statement.kind not in _ADMITTED.get(mode, frozenset()):
            if mode == "read":
                return _refusal("dp_not_admitted", say("A {kind} statement cannot run in a read", kind=statement.kind))
            if statement.kind == "ddl":
                return _refusal(
                    "dp_not_admitted",
                    say("Spanner cannot hold a structure change in a transaction; run it with Auto-commit"),
                )
            return _refusal("dp_not_admitted", say("A {kind} statement is not run here", kind=statement.kind))
        if mixed:
            return _refusal(
                "dp_not_admitted",
                say("Spanner changes structure outside any transaction, so a structure change runs only with other structure changes"),
            )
        return None

    async def _one(
        self, statement: PreparedStatement, target: ConsoleDatabase, transaction: Transaction | None
    ) -> StatementFinished:
        began = time.monotonic()
        limits = self._request.limits
        try:
            text, values = bound(statement, self._request.parameters, target.dialect)
        except ValueError as refusal:
            return StatementFinished(
                ordinal=statement.ordinal,
                status="failed",
                duration_ms=0,
                diagnostic=QueryDiagnostic(code="dp_parameter", category="data", message=str(refusal)),
            )
        try:
            async with asyncio.timeout(limits.statement_timeout_seconds):
                if transaction is not None and (statement.kind == "dml" or transaction.id is not None):
                    # Once the transaction has begun, a read sees what it wrote.
                    answer = await transaction.execute(text, untyped=values)
                else:
                    answer = await self._read(target, text, values)
        except TimeoutError:
            if self._held is None and self._session_name is not None:
                await self._session.delete_session(self._session_name)
            return self._stopped(statement, began, timed_out=True)
        except AdapterError as failure:
            if self._cancelled:
                return self._stopped(statement, began, timed_out=False)
            return StatementFinished(
                ordinal=statement.ordinal,
                status="failed",
                duration_ms=self._since(began),
                diagnostic=diagnostic_of(failure),
            )
        except Gone:
            return self._stopped(statement, began, timed_out=False)
        result: MaterialisedResult | None = None
        try:
            if answer.fields:
                result = materialise(answer, limits, self._tally)
        except ResultTooLarge as large:
            return StatementFinished(
                ordinal=statement.ordinal,
                status="succeeded",
                duration_ms=self._since(began),
                diagnostic=QueryDiagnostic(code="result_too_large", category="resource", message=large.message),
            )
        if statement.kind == "dml":
            self.ran.mutating += 1
            self.ran.affected += answer.row_count or 0
        return StatementFinished(
            ordinal=statement.ordinal,
            status="succeeded",
            duration_ms=self._since(began),
            row_count=None if result is None else len(result.rows),
            affected_rows=answer.row_count if statement.kind == "dml" else None,
            result=result,
        )

    async def _read(self, target: ConsoleDatabase, text: str, values: dict[str, Any]) -> ResultSet:
        assert self._session_name is not None
        body: dict[str, Any] = {"sql": text, "transaction": {"singleUse": {"readOnly": {"strong": True}}}}
        if values:
            body["params"] = values
        return result_of(await self._session.call("POST", f"/{self._session_name}:executeSql", body=body))

    async def _ddl(self, target: ConsoleDatabase, batch: list[PreparedStatement]) -> AsyncIterator[QueryEvent]:
        """One `updateDatabaseDdl` for the batch; each statement said as Spanner applied it."""
        for statement in batch:
            yield StatementStarted(ordinal=statement.ordinal)
        began = time.monotonic()
        failure: AdapterError | None = None
        applied = 0
        try:
            operation = await self._session.update_ddl(
                target.instance, target.database, [one.text for one in batch], raises=False
            )
            # Spanner applies the batch in order and stops at the first it
            # refuses; each one applied has its commit time (checked).
            applied = len(((operation.get("metadata") or {}).get("commitTimestamps")) or [])
            error = operation.get("error")
            if isinstance(error, dict):
                failure = AdapterError("config", str(error.get("message") or "")[:500].replace("\\n", "\n"))
            else:
                applied = len(batch)
        except AdapterError as refused:
            failure = refused
        effect = SchemaEffect(reload_node_ids=[database_id(target.instance, target.database)])
        for index, statement in enumerate(batch):
            if index < applied:
                yield StatementFinished(
                    ordinal=statement.ordinal, status="succeeded", duration_ms=self._since(began), effect=effect
                )
            elif index == applied and failure is not None:
                yield StatementFinished(
                    ordinal=statement.ordinal,
                    status="failed",
                    duration_ms=self._since(began),
                    diagnostic=diagnostic_of(failure),
                    effect=effect if applied else None,
                )
            else:
                yield StatementFinished(ordinal=statement.ordinal, status="not_run", duration_ms=0)

    def _stopped(self, statement: PreparedStatement, began: float, *, timed_out: bool) -> StatementFinished:
        status: StatementStatus = "timed_out" if timed_out else "cancelled"
        return StatementFinished(
            ordinal=statement.ordinal,
            status=status,
            duration_ms=self._since(began),
            diagnostic=QueryDiagnostic(
                code="timeout" if timed_out else "cancelled",
                category="timeout" if timed_out else "cancelled",
                message=say("The statement ran out of time") if timed_out else say("Cancelled"),
            ),
        )

    @staticmethod
    def _since(began: float) -> int:
        return int((time.monotonic() - began) * 1000)


class SpannerTransaction:
    """A read-write transaction held between requests on a session of its own (D66)."""

    def __init__(self, session: SpannerSession, database: ConsoleDatabase, name: str, context: TransactionContext) -> None:
        self._session = session
        self.database = database
        self._name = name
        self._context = context
        self.transaction = Transaction(session, database.instance, database.database, name)
        self.session_name = name
        self._open = True
        self._broken = False
        self._statements = 0
        self._mutating = 0
        self._affected = 0

    def execute(self, request: QueryRequest) -> SpannerExecution:
        if not self._open:
            raise AdapterError("unknown", say("This transaction is no longer open"))
        if self._broken:
            raise AdapterError("unknown", say("This transaction failed and can only be rolled back"))
        limits = request.limits.model_copy(update={"statement_timeout_seconds": self._context.statement_timeout_seconds})
        return SpannerExecution(self._session, request.model_copy(update={"limits": limits, "mode": "manual"}), self)

    async def rehearse(self, request: QueryRequest) -> QueryRehearsal:
        raise AdapterError("config", say("A held Spanner transaction is not tried out first; its changes wait for Commit"))

    def absorb(self, run: Any) -> None:
        if not isinstance(run, SpannerExecution):
            return
        self._statements += 1
        self._mutating += run.ran.mutating
        self._affected += run.ran.affected
        if run.ran.failed:
            # Spanner keeps a transaction usable after a failed statement, but
            # a failed DML leaves what it did unknown: only a rollback is safe.
            self._broken = True

    def state(self) -> TransactionState:
        return TransactionState(
            open=self._open,
            broken=self._broken,
            statements=self._statements,
            mutating_statements=self._mutating,
            affected_rows=self._affected,
        )

    async def commit(self) -> None:
        if self._broken:
            raise AdapterError("unknown", say("This transaction failed and can only be rolled back"))
        await self._end(commit=True)

    async def rollback(self) -> None:
        await self._end(commit=False)

    async def aclose(self) -> None:
        await self._end(commit=False)

    async def _end(self, *, commit: bool) -> None:
        if not self._open:
            return
        self._open = False
        try:
            if commit:
                await self.transaction.commit()
            else:
                await self.transaction.rollback()
        finally:
            await self._session.delete_session(self._name)


class SpannerQuery:
    """Spanner as a source that accepts complete SQL (D531)."""

    def __init__(self, session: SpannerSession) -> None:
        self._session = session

    def profile(self) -> QueryProfile:
        return QueryProfile(
            dialect="spanner",
            parameter_syntax="named_at",
            statement_modes=["read", "auto_commit", "manual"],
            supports_cancel=True,
            default_timeout_seconds=DEFAULT_TIMEOUT_SECONDS,
            max_timeout_seconds=MAX_TIMEOUT_SECONDS,
        )

    def open(self, request: QueryRequest) -> SpannerExecution:
        return SpannerExecution(self._session, request)

    async def begin(self, context: TransactionContext) -> SpannerTransaction:
        target = await console_database(self._session)
        name = await self._session.new_session(target.instance, target.database)
        return SpannerTransaction(self._session, target, name, context)

    async def rehearse(self, request: QueryRequest) -> QueryRehearsal:
        """DML run in a read-write transaction and rolled back; DDL cannot be (D66)."""
        script = prepare(request.text)
        target = await console_database(self._session)
        name = await self._session.new_session(target.instance, target.database)
        transaction = Transaction(self._session, target.instance, target.database, name)
        found: list[RehearsedStatement] = []
        blocked = False
        try:
            for statement in script.statements:
                if blocked or statement.kind == "ddl":
                    found.append(RehearsedStatement(ordinal=statement.ordinal, outcome="not_run"))
                    continue
                if statement.refused is not None:
                    found.append(
                        RehearsedStatement(
                            ordinal=statement.ordinal,
                            outcome="blocked",
                            diagnostic=_refusal("dp_not_admitted", statement.refused),
                        )
                    )
                    blocked = True
                    continue
                try:
                    text, values = bound(statement, request.parameters, target.dialect)
                    answer = await transaction.execute(text, untyped=values)
                except (AdapterError, ValueError) as failure:
                    message = failure.message if isinstance(failure, AdapterError) else str(failure)
                    found.append(
                        RehearsedStatement(
                            ordinal=statement.ordinal,
                            outcome="failed",
                            diagnostic=QueryDiagnostic(code="rehearsal", category="data", message=message),
                        )
                    )
                    blocked = True
                    continue
                found.append(
                    RehearsedStatement(
                        ordinal=statement.ordinal,
                        outcome="ok",
                        command_tag=statement.text.split(None, 1)[0].upper(),
                        affected_rows=answer.row_count if statement.kind == "dml" else None,
                    )
                )
        finally:
            await transaction.rollback()
            await self._session.delete_session(name)
        return QueryRehearsal(statements=found, blocked=blocked, runnable=not blocked)
