"""PartiQL somebody wrote, run on DynamoDB with ExecuteStatement (D62, D516).

DynamoDB has no transaction a run could hold open and no dry run: a write is
kept the moment it is answered. So a run that writes holds that one statement
alone, as Cassandra's does (D343). A statement is classed by its first word:
SELECT reads; INSERT, UPDATE and DELETE write; nothing else is taken.

A refused statement is told in DynamoDB's own words, ARNs taken out: the
person wrote it and needs to know what is wrong with it (D184 otherwise keeps
AWS's messages back).
"""

import time
from collections.abc import AsyncIterator
from decimal import Decimal
from typing import Any

from app.adapters.dynamodb.relation import DynamodbRelation
from app.adapters.dynamodb.session import DynamodbSession
from app.adapters.dynamodb.values import Tag, column_type, read_cell, tag_of
from app.adapters.query import (
    GeneratedQuery,
    GenerateQueryRequest,
    MaterialisedResult,
    PreparedScript,
    PreparedStatement,
    QueryDiagnostic,
    QueryEvent,
    QueryLimits,
    QueryNotice,
    QueryProfile,
    QueryRequest,
    ResultColumn,
    StatementClass,
    StatementFinished,
    StatementStarted,
)
from app.core.translation import say

DEFAULT_TIMEOUT_SECONDS = 30
MAX_TIMEOUT_SECONDS = 300
# Pages one SELECT may read; each is a request of up to a megabyte.
PAGES_AT_MOST = 100

_CLASSES: dict[str, StatementClass] = {
    "SELECT": "read",
    "INSERT": "dml",
    "UPDATE": "dml",
    "DELETE": "dml",
}
_ADMITTED: dict[str, frozenset[str]] = {
    "read": frozenset({"read"}),
    "auto_commit": frozenset({"read", "dml"}),
}


def _split(text: str) -> list[tuple[int, int]]:
    """Statements by `;` outside a quoted string, identifier or comment."""
    spans: list[tuple[int, int]] = []
    start = 0
    index = 0
    quote: str | None = None
    while index < len(text):
        char = text[index]
        if quote is not None:
            if char == quote:
                if text[index + 1 : index + 2] == quote:
                    index += 1
                else:
                    quote = None
        elif char in ("'", '"'):
            quote = char
        elif text.startswith("--", index):
            end = text.find("\n", index)
            index = len(text) if end < 0 else end
            continue
        elif char == ";":
            spans.append((start, index))
            start = index + 1
        index += 1
    spans.append((start, len(text)))
    return [(begin, end) for begin, end in spans if _first_word(text[begin:end])]


def _first_word(text: str) -> str:
    """The statement's first word, past whole lines of comment."""
    for line in text.splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("--"):
            return stripped.split()[0].upper()
    return ""


def _has_parameter(text: str) -> bool:
    quote: str | None = None
    for char in text:
        if quote is not None:
            quote = None if char == quote else quote
        elif char in ("'", '"'):
            quote = char
        elif char == "?":
            return True
    return False


def prepare(text: str) -> PreparedScript:
    statements: list[PreparedStatement] = []
    for ordinal, (start, end) in enumerate(_split(text)):
        body = text[start:end]
        first = _first_word(body)
        kind = _CLASSES.get(first, "unknown")
        refused: str | None = None
        if kind == "unknown":
            refused = say("PartiQL for DynamoDB takes SELECT, INSERT, UPDATE and DELETE")
        elif _has_parameter(body):
            refused = say("Write the values into the statement; ? parameters are not taken here")
        statements.append(
            PreparedStatement(
                ordinal=ordinal,
                start=start,
                end=end,
                text=body.strip(),
                kind=kind,
                risk="high" if first == "DELETE" else "low",
                destructive=first == "DELETE",
                refused=refused,
            )
        )
    return PreparedScript(statements=statements)


def _materialise(items: list[dict[str, Any]], limits: QueryLimits) -> MaterialisedResult:
    """Columns in the order attributes are met, typed by what the items agree on."""
    names: list[str] = []
    tags: dict[str, Tag | None] = {}
    for item in items[: limits.max_result_rows]:
        for name, value in item.items():
            tag = tag_of(value)
            if name not in tags:
                names.append(name)
                tags[name] = None if tag == "NULL" else tag
            elif tag != "NULL" and tags[name] != tag:
                tags[name] = tag if tags[name] is None else "mixed"
    columns = [ResultColumn(id=str(index), name=name, type=column_type(tags[name])) for index, name in enumerate(names)]
    rows: list[list[str | None]] = []
    used = 0
    for item in items[: limits.max_result_rows]:
        row = [read_cell(item.get(name)) for name in names]
        for cell in row:
            size = 0 if cell is None else len(cell.encode())
            if size > limits.max_cell_bytes:
                raise ValueError(say("A value is larger than one cell may be"))
            used += size
        if used > limits.max_result_bytes:
            raise ValueError(say("This result is larger than one result may be"))
        rows.append(row)
    return MaterialisedResult(
        columns=columns, rows=rows, truncated=len(items) > limits.max_result_rows, bytes_used=used
    )


class DynamodbExecution:
    """One run: its statements one after another, each kept as it ends."""

    def __init__(self, session: DynamodbSession, request: QueryRequest) -> None:
        self._session = session
        self._request = request
        self._cancelled = False

    def events(self) -> AsyncIterator[QueryEvent]:
        return self._run()

    async def cancel(self) -> None:
        """Stop between pages; a request already sent is let finish."""
        self._cancelled = True

    async def _run(self) -> AsyncIterator[QueryEvent]:
        script = prepare(self._request.text)
        started = time.monotonic()
        alone = len(script.statements) == 1
        stopped = False
        for statement in script.statements:
            if stopped:
                yield StatementFinished(ordinal=statement.ordinal, status="not_run", duration_ms=0)
                continue
            if self._cancelled:
                yield StatementFinished(ordinal=statement.ordinal, status="cancelled", duration_ms=0)
                stopped = True
                continue
            if time.monotonic() - started > self._request.limits.script_timeout_seconds:
                yield StatementFinished(ordinal=statement.ordinal, status="timed_out", duration_ms=0)
                stopped = True
                continue
            yield StatementStarted(ordinal=statement.ordinal)
            finished = await self._one(statement, alone=alone)
            yield finished
            stopped = finished.status != "succeeded"

    def _refused(self, statement: PreparedStatement, alone: bool) -> QueryDiagnostic | None:
        if statement.refused is not None:
            return QueryDiagnostic(code="dp_refused", category="syntax", message=statement.refused)
        mode = self._request.mode
        if statement.kind not in _ADMITTED.get(mode, frozenset()):
            message = (
                say("A {kind} statement cannot run in a read", kind=statement.kind)
                if mode == "read"
                else say("A {kind} statement is not run here", kind=statement.kind)
            )
            return QueryDiagnostic(code="dp_not_admitted", category="read_only", message=message)
        if statement.kind == "dml" and not alone:
            return QueryDiagnostic(
                code="dp_not_admitted",
                category="read_only",
                message=say(
                    "DynamoDB keeps a change the moment it is made and cannot undo it, so a "
                    "change cannot share a run with other statements; run it on its own"
                ),
            )
        return None

    async def _one(self, statement: PreparedStatement, *, alone: bool) -> StatementFinished:
        refused = self._refused(statement, alone)
        if refused is not None:
            return StatementFinished(ordinal=statement.ordinal, status="failed", duration_ms=0, diagnostic=refused)
        began = time.monotonic()
        limits = self._request.limits
        items: list[dict[str, Any]] = []
        units = Decimal(0)
        token = ""
        for _ in range(PAGES_AT_MOST):
            params: dict[str, Any] = {"Statement": statement.text, "ReturnConsumedCapacity": "TOTAL"}
            if token:
                params["NextToken"] = token
            answer, message = await self._session.api.message_of("dynamodb", "execute_statement", params)
            if answer is None:
                return StatementFinished(
                    ordinal=statement.ordinal,
                    status="failed",
                    duration_ms=self._since(began),
                    diagnostic=QueryDiagnostic(
                        code="dynamodb", category="syntax", message=message or say("The statement could not be run")
                    ),
                )
            items += [dict(one) for one in answer.get("Items") or []]
            spent = (answer.get("ConsumedCapacity") or {}).get("CapacityUnits")
            if isinstance(spent, int | float | Decimal):
                units += Decimal(str(spent))
            token = str(answer.get("NextToken") or "")
            if not token or len(items) > limits.max_result_rows or self._cancelled:
                break
            if time.monotonic() - began > limits.statement_timeout_seconds:
                return StatementFinished(ordinal=statement.ordinal, status="timed_out", duration_ms=self._since(began))
        notices = [
            QueryNotice(
                severity="INFO",
                message=say("Used {units} capacity units", units=f"{units.normalize():f}"),
            )
        ]
        if statement.kind != "read":
            return StatementFinished(
                ordinal=statement.ordinal,
                status="succeeded",
                duration_ms=self._since(began),
                command_tag=_first_word(statement.text),
                notices=notices,
            )
        try:
            result = _materialise(items, limits)
        except ValueError as refusal:
            return StatementFinished(
                ordinal=statement.ordinal,
                status="succeeded",
                duration_ms=self._since(began),
                diagnostic=QueryDiagnostic(code="result_too_large", category="resource", message=str(refusal)),
            )
        return StatementFinished(
            ordinal=statement.ordinal,
            status="succeeded",
            duration_ms=self._since(began),
            command_tag="SELECT",
            row_count=len(result.rows),
            result=result,
            notices=notices,
        )

    @staticmethod
    def _since(began: float) -> int:
        return int((time.monotonic() - began) * 1000)


def quoted(name: str) -> str:
    """A PartiQL identifier: double quotes, a quote inside doubled."""
    return '"' + name.replace('"', '""') + '"'


class DynamodbQuery:
    def __init__(self, session: DynamodbSession, relation: DynamodbRelation) -> None:
        self._session = session
        self._relation = relation

    async def generate(self, request: GenerateQueryRequest) -> GeneratedQuery:
        """A statement about a table (D520). `SELECT *` rather than the
        sample's attributes: they are not all there are, and DynamoDB bills by
        the item read, not by the attributes returned."""
        facts = await self._relation.facts(request.node_id)
        if request.kind == "name":
            return GeneratedQuery(text=quoted(facts.name))
        if request.kind == "columns":
            return GeneratedQuery(text=", ".join(quoted(field.name) for field in facts.fields))
        note = say(
            "Without a WHERE that fixes the partition key ({key}), this is a Scan of the whole table, "
            "billed for every item read",
            key=facts.partition.name,
        )
        return GeneratedQuery(text=f"-- {note}\nSELECT * FROM {quoted(facts.name)}")  # noqa: S608 - the table's own name, quoted

    def profile(self) -> QueryProfile:
        return QueryProfile(
            dialect="partiql",
            parameter_syntax="none",
            statement_modes=["read", "auto_commit"],
            supports_cancel=True,
            default_timeout_seconds=DEFAULT_TIMEOUT_SECONDS,
            max_timeout_seconds=MAX_TIMEOUT_SECONDS,
        )

    def prepare(self, text: str) -> PreparedScript:
        return prepare(text)

    def open(self, request: QueryRequest) -> DynamodbExecution:
        return DynamodbExecution(self._session, request)
