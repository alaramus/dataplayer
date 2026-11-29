"""Rows edited in the grid, where paid queries are allowed and a key is declared (D491).

BigQuery's rows have no identity of their own, so a row is named by the
primary key its table declares (`PRIMARY KEY … NOT ENFORCED`, read from
`tables.get`); a table without one is not edited here. A row's handle carries
its key and the cells it was read with, so an edit answers with the row as it
now is without reading it again.

Every edit is DML, which bills: a batch of rows is one script in one
transaction, each statement followed by `ASSERT @@row_count = …`, so a row
that is gone undoes the whole batch (*checked*). The script's dry run is the
price (D484): above the ceiling it is refused, above the question threshold
too — the grid cannot stop to ask — with the console named instead.
"""

import json
import time
from collections.abc import Sequence
from typing import Any

from app.adapters.bigquery.cost import billed, judge
from app.adapters.bigquery.paid import allowed
from app.adapters.bigquery.relation import CHANGEABLE, BigqueryRelation, TableFacts
from app.adapters.bigquery.session import BigquerySession, Parameters, job_error
from app.adapters.bigquery.types import base_type, is_array, parameter_of, quoted
from app.adapters.protocol import AdapterError
from app.adapters.update import (
    CellEdit,
    CellsRejected,
    CellsUpdated,
    DeleteRowsRequest,
    DeleteRowsResult,
    RejectedCell,
    RowConflict,
    RowEdit,
    UpdateCellRequest,
    UpdateCellResult,
    UpdateCellsRequest,
    UpdateCellsResult,
    UpdatedRow,
)
from app.core.translation import N_, say

# The types a cell is edited in as text; others are written in the console.
EDITABLE = frozenset({"INT64", "NUMERIC", "BIGNUMERIC", "FLOAT64", "BOOL", "STRING", "DATE", "DATETIME", "TIMESTAMP", "TIME"})
GONE = "dataplayer: a row is gone"
EDIT_SECONDS = 120.0
EDIT_QUESTION = N_("This change would read {cost}; make it in the console, where the cost is asked about")


def key_of(facts: TableFacts) -> list[str]:
    """The primary key the table declares, in its order; empty when none."""
    primary = ((facts.body.get("tableConstraints") or {}).get("primaryKey") or {}).get("columns") or []
    return [str(name) for name in primary]


def editable_field(field: dict[str, Any]) -> bool:
    return not is_array(field) and base_type(field) in EDITABLE


def edit_refusal(session: BigquerySession, facts: TableFacts) -> str | None:
    """Why this table's rows are not edited in the grid, or None when they are."""
    if not allowed(session):
        return say("BigQuery's rows are changed with DML in the console, not in the grid")
    if facts.type not in CHANGEABLE:
        return say("Rows are changed in a table only")
    key = key_of(facts)
    if not key:
        return say("This table declares no primary key, so a row cannot be named; change it in the console")
    fields = {str(field.get("name")): field for field in facts.fields}
    if any(name not in fields or not editable_field(fields[name]) for name in key):
        return say("A column of this table's key is of a type the grid cannot name a row by")
    return None


def handle_of(facts: TableFacts, row: list[str | None]) -> str:
    """The key and the cells a row was read with, as one opaque string."""
    names = [str(field.get("name")) for field in facts.fields]
    key = [row[names.index(name)] for name in key_of(facts)]
    return json.dumps([key, row], ensure_ascii=False, separators=(",", ":"))


def _parsed(handle: str, facts: TableFacts) -> tuple[list[str | None], list[str | None]]:
    try:
        key, row = json.loads(handle)
    except (ValueError, TypeError):
        raise ValueError(say("That row handle is not one this source issued")) from None
    if not isinstance(key, list) or not isinstance(row, list) or len(row) != len(facts.fields):
        raise RowConflict(say("The table changed since the row was read; read it again"))
    return key, row


class BigqueryEdits:
    def __init__(self, relation: BigqueryRelation) -> None:
        self._relation = relation
        self._session = relation.session

    async def _table(self, node_id: str) -> TableFacts:
        facts = await self._relation.facts(node_id)
        refused = edit_refusal(self._session, facts)
        if refused is not None:
            raise ValueError(refused)
        return facts

    @staticmethod
    def _where(facts: TableFacts, key: list[str | None], params: dict[str, tuple[str, str | None]], at: int) -> str:
        fields = {str(field.get("name")): field for field in facts.fields}
        parts = []
        for index, name in enumerate(key_of(facts)):
            value = key[index]
            if value is None:
                parts.append(f"{quoted(name)} IS NULL")
                continue
            parts.append(f"{quoted(name)} = @k{at}_{index}")
            params[f"k{at}_{index}"] = parameter_of(fields[name], value)
        return " AND ".join(parts)

    async def _run(self, facts: TableFacts, statements: Sequence[tuple[str, int]], params: Parameters) -> None:
        """One script in one transaction, priced first; a missing row undoes it."""
        lines = ["BEGIN TRANSACTION;"]
        for statement, rows in statements:
            lines.append(statement + ";")
            lines.append(f"ASSERT @@row_count = {rows} AS '{GONE}';")
        lines.append("COMMIT TRANSACTION;")
        script = "\n".join(lines)
        location = facts.location
        _, dry = await self._session.insert_job(script, params, location=location, job_label="grid", dry=True)
        processed = int(((dry.get("statistics") or {}).get("totalBytesProcessed")) or 0)
        judged = judge(self._session.options, billed(processed, len(statements)), None, EDIT_QUESTION)
        if judged.question is not None:
            raise ValueError(judged.question)
        job, _ = await self._session.insert_job(script, params, location=location, job_label="grid")
        body = await self._session.finished(job, deadline=time.monotonic() + EDIT_SECONDS)
        if body is None:
            raise AdapterError("timeout", say("BigQuery did not finish the change in time; it may still finish"))
        failed = job_error(body)
        if failed is not None:
            if GONE in failed[1]:
                raise RowConflict(say("A row was changed or removed since it was read; read it again"))
            raise AdapterError("config", failed[1][:500] or failed[0])

    async def update_cell(self, request: UpdateCellRequest) -> UpdateCellResult:
        result = await self.update_cells(
            UpdateCellsRequest(
                node_id=request.node_id,
                rows=[
                    RowEdit(row_handle=request.row_handle, cells=[CellEdit(column=request.column, value=request.value)])
                ],
            )
        )
        if isinstance(result, CellsRejected):
            raise ValueError(say('Invalid value for column "{name}"', name=request.column))
        row = result.rows[0]
        return UpdateCellResult(values=row.values, row_handle=row.row_handle)

    async def update_cells(self, request: UpdateCellsRequest) -> UpdateCellsResult:
        facts = await self._table(request.node_id)
        fields = {str(field.get("name")): field for field in facts.fields}
        names = [str(field.get("name")) for field in facts.fields]
        key = set(key_of(facts))
        params: dict[str, tuple[str, str | None]] = {}
        statements: list[tuple[str, int]] = []
        rejected: list[RejectedCell] = []
        updated: list[UpdatedRow] = []
        for at, edit in enumerate(request.rows):
            key_values, row = _parsed(edit.row_handle, facts)
            sets = []
            for index, cell in enumerate(edit.cells):
                field = fields.get(cell.column)
                if field is None:
                    raise ValueError(say('Relation has no column "{column}"', column=cell.column))
                if cell.column in key or not editable_field(field):
                    raise ValueError(say('Column "{column}" is not edited in the grid', column=cell.column))
                name = f"v{at}_{index}"
                if cell.value is None:
                    params[name] = (base_type(field), None)
                else:
                    try:
                        params[name] = parameter_of(field, cell.value)
                    except ValueError:
                        rejected.append(RejectedCell(row=at, column=cell.column))
                        continue
                sets.append(f"{quoted(cell.column)} = @{name}")
                row[names.index(cell.column)] = cell.value
            statements.append(
                (f"UPDATE {facts.path} SET {', '.join(sets)} WHERE {self._where(facts, key_values, params, at)}", 1)  # noqa: S608 - names are the table's own, quoted; values parameters
            )
            updated.append(UpdatedRow(row_handle=handle_of(facts, row), values=row))
        if rejected:
            return CellsRejected(cells=rejected)
        await self._run(facts, statements, params)
        return CellsUpdated(rows=updated)

    async def delete_rows(self, request: DeleteRowsRequest) -> DeleteRowsResult:
        facts = await self._table(request.node_id)
        params: dict[str, tuple[str, str | None]] = {}
        conditions = []
        for at, handle in enumerate(request.row_handles):
            key_values, _ = _parsed(handle, facts)
            conditions.append(f"({self._where(facts, key_values, params, at)})")
        statement = f"DELETE FROM {facts.path} WHERE {' OR '.join(conditions)}"  # noqa: S608 - names are the table's own, quoted; values parameters
        await self._run(facts, [(statement, len(request.row_handles))], params)
        return DeleteRowsResult(deleted=len(request.row_handles))
