"""Rows of a Spanner table changed by their primary key (D530).

Every Spanner table has a primary key, so a row's handle is its key's cells
and a digest of the whole row as the page showed it. A change is one
read-write transaction: each row read again by its key, its digest compared,
then mutations committed in the same transaction; Spanner's locks make the
read and the write one. A mutation takes values in the JSON rows arrive in,
in both dialects, so no statement is composed for an update or a delete. One
row inserted alone is `INSERT … THEN RETURN` (`RETURNING` in PostgreSQL), so a
key or a value filled by a default comes back to the grid.
"""

from dataclasses import dataclass
from typing import Any

from app.adapters.fetch import FetchColumn
from app.adapters.row_handles import decode_handle, encode_handle, version_of
from app.adapters.spanner.inspection import ColumnFacts, TableFacts
from app.adapters.spanner.relation import SpannerRelation
from app.adapters.spanner.session import Parameters, SpannerSession, Transaction
from app.adapters.spanner.shape import columns_of, read_columns
from app.adapters.spanner.sql import SQL, Composable, Identifier, Params, Table
from app.adapters.spanner.types import cells, value_of
from app.adapters.update import (
    CellEdit,
    CellsRejected,
    CellsUpdated,
    DeleteRowsRequest,
    DeleteRowsResult,
    InsertRowRequest,
    InsertRowResult,
    InsertRowsRequest,
    InsertRowsResult,
    RejectedCell,
    RejectedValue,
    RowConflict,
    RowEdit,
    RowsInserted,
    UpdateCellRequest,
    UpdateCellResult,
    UpdateCellsRequest,
    UpdateCellsResult,
    UpdatedRow,
    ValuesRejected,
)
from app.core.translation import say

# A value shown back with a refusal is cut to this many characters.
_SHOWN = 200


def edit_refusal(facts: TableFacts) -> str | None:
    """Why this relation's rows are not changed here, or nothing."""
    if facts.is_view:
        return say("A view's rows are its query's; change the tables it reads")
    if not facts.key:
        return say("This table has no primary key to name a row by")
    return None


def editable(facts: TableFacts, column: ColumnFacts) -> bool:
    """A key names the row and is not changed in place; a generated column is Spanner's."""
    return column.stored and column.type.readable and column.name not in facts.key


def shaped_columns(facts: TableFacts) -> list[FetchColumn]:
    refused = edit_refusal(facts)
    found = columns_of(facts)
    if refused is not None:
        return found
    by_name = {column.name: column for column in facts.columns}
    return [
        column.model_copy(
            update={
                "editable": editable(facts, by_name[column.name]),
                "insertable": by_name[column.name].stored,
            }
        )
        for column in found
    ]


def handle_of(facts: TableFacts, row: list[str | None]) -> str | None:
    """The key's cells and a digest of the row as shown."""
    if edit_refusal(facts) is not None:
        return None
    positions = {column.name: index for index, column in enumerate(read_columns(facts))}
    if any(name not in positions for name in facts.key):
        return None
    return encode_handle([row[positions[name]] for name in facts.key], version_of(row))


@dataclass(frozen=True)
class Named:
    """A row named by a handle: its key's values as Spanner reads them."""

    key: list[Any]
    version: str


def named(facts: TableFacts, handle: str) -> Named:
    found = decode_handle(handle, len(facts.key), nulls=True)
    values: list[Any] = []
    for name, text in zip(facts.key, found.keys, strict=True):
        column = facts.column(name)
        assert column is not None
        try:
            values.append(value_of(column.type, text))
        except ValueError:
            raise ValueError(say("The row handle is not valid for this relation")) from None
    return Named(values, found.version)


def _key_condition(facts: TableFacts, key: list[Any], params: Params) -> Composable:
    parts: list[Composable] = []
    for name, value in zip(facts.key, key, strict=True):
        column = facts.column(name)
        assert column is not None
        if value is None:
            parts.append(SQL("{} IS NULL").format(Identifier(facts.dialect, name)))
        else:
            parts.append(SQL("{} = {}").format(Identifier(facts.dialect, name), params.add(value, column.type.json)))
    return SQL(" AND ").join(parts)


def _select(facts: TableFacts, key: list[Any]) -> tuple[str, Parameters]:
    params = Params(facts.dialect)
    statement = SQL("SELECT {} FROM {} WHERE {}").format(
        SQL(", ").join(Identifier(facts.dialect, column.name) for column in read_columns(facts)),
        Table(facts.dialect, facts.schema, facts.name),
        _key_condition(facts, key, params),
    )
    return statement.text(), params.values


async def _current(transaction: Transaction, facts: TableFacts, key: list[Any]) -> list[str | None] | None:
    text, params = _select(facts, key)
    answer = await transaction.execute(text, params)
    if not answer.rows:
        return None
    return cells(answer.fields, answer.rows[0])


def _checked_value(facts: TableFacts, column_name: str, text: str | None) -> Any:
    column = facts.column(column_name)
    if column is None:
        raise ValueError(say('Relation has no column "{column}"', column=column_name))
    if text is not None and text.strip().lower() == "spanner.commit_timestamp()" and not column.commit_timestamp:
        raise ValueError(column_name)
    return value_of(column.type, text)


class SpannerEdits:
    def __init__(self, session: SpannerSession, relation: SpannerRelation) -> None:
        self._session = session
        self._relation = relation

    async def _facts(self, node_id: str) -> TableFacts:
        facts = await self._relation.facts(node_id)
        refused = edit_refusal(facts)
        if refused is not None:
            raise ValueError(refused)
        return facts

    async def update_cell(self, request: UpdateCellRequest) -> UpdateCellResult:
        result = await self.update_cells(
            UpdateCellsRequest(
                node_id=request.node_id,
                rows=[RowEdit(row_handle=request.row_handle, cells=[CellEdit(column=request.column, value=request.value)])],
            )
        )
        if isinstance(result, CellsRejected):
            raise ValueError(say('Invalid value for column "{name}"', name=request.column))
        row = result.rows[0]
        return UpdateCellResult(values=row.values, row_handle=row.row_handle)

    async def update_cells(self, request: UpdateCellsRequest) -> UpdateCellsResult:
        facts = await self._facts(request.node_id)
        editable_names = {column.name for column in facts.columns if editable(facts, column)}
        rejected: list[RejectedCell] = []
        planned: list[tuple[Named, list[str], list[Any]]] = []
        for index, row in enumerate(request.rows):
            target = named(facts, row.row_handle)
            names: list[str] = []
            values: list[Any] = []
            for edit in row.cells:
                if edit.column not in editable_names:
                    raise ValueError(say('Column "{column}" cannot be edited here', column=edit.column))
                try:
                    values.append(_checked_value(facts, edit.column, edit.value))
                except ValueError:
                    rejected.append(RejectedCell(row=index, column=edit.column))
                    continue
                names.append(edit.column)
            planned.append((target, names, values))
        if rejected:
            return CellsRejected(cells=rejected)

        async def work(transaction: Transaction) -> None:
            for target, names, values in planned:
                current = await _current(transaction, facts, target.key)
                if current is None or version_of(current) != target.version:
                    raise RowConflict()
                transaction.mutations.append(
                    {
                        "update": {
                            "table": facts.mutation_name,
                            "columns": [*facts.key, *names],
                            "values": [[*target.key, *values]],
                        }
                    }
                )

        await self._session.read_write(facts.instance, facts.database, work)
        updated: list[UpdatedRow] = []
        for target, _, _ in planned:
            values_now = await self._read(facts, target.key)
            if values_now is None:
                raise RowConflict()
            handle = handle_of(facts, values_now)
            assert handle is not None
            updated.append(UpdatedRow(row_handle=handle, values=values_now))
        return CellsUpdated(rows=updated)

    async def _read(self, facts: TableFacts, key: list[Any]) -> list[str | None] | None:
        text, params = _select(facts, key)
        answer = await self._session.query(facts.instance, facts.database, text, params)
        return cells(answer.fields, answer.rows[0]) if answer.rows else None

    async def insert_row(self, request: InsertRowRequest) -> InsertRowResult:
        """`INSERT … THEN RETURN`, so a key or a value a default filled comes back."""
        facts = await self._facts(request.node_id)
        params = Params(facts.dialect)
        names: list[str] = []
        places: list[Composable] = []
        for item in request.values:
            column = facts.column(item.column)
            if column is None or not column.stored:
                raise ValueError(say('Column "{column}" cannot be written here', column=item.column))
            try:
                value = _checked_value(facts, item.column, item.value)
            except ValueError:
                raise ValueError(say('Invalid value for column "{name}"', name=item.column)) from None
            names.append(item.column)
            if value == "spanner.commit_timestamp()":
                pending = "SPANNER.PENDING_COMMIT_TIMESTAMP()" if facts.dialect.postgres else "PENDING_COMMIT_TIMESTAMP()"
                places.append(SQL(pending))
            else:
                places.append(params.add(value, column.type.json))
        selected = SQL(", ").join(Identifier(facts.dialect, column.name) for column in read_columns(facts))
        returning = SQL(" RETURNING {}" if facts.dialect.postgres else " THEN RETURN {}").format(selected)
        table = Table(facts.dialect, facts.schema, facts.name)
        if not names:
            raise ValueError(say("Give the new row at least one value"))
        statement = SQL("INSERT INTO {} ({}) VALUES ({})").format(
            table,
            SQL(", ").join(Identifier(facts.dialect, name) for name in names),
            SQL(", ").join(places),
        )
        statement += returning

        async def work(transaction: Transaction) -> list[str | None]:
            answer = await transaction.execute(statement.text(), params.values)
            return cells(answer.fields, answer.rows[0]) if answer.rows else []

        row: list[str | None] = await self._session.read_write(facts.instance, facts.database, work)
        return InsertRowResult(values=row, row_handle=handle_of(facts, row) if row else None)

    async def insert_rows(self, request: InsertRowsRequest) -> InsertRowsResult:
        """One `insert` mutation of every row, committed together or not at all."""
        facts = await self._facts(request.node_id)
        for name in request.columns:
            column = facts.column(name)
            if column is None or not column.stored:
                raise ValueError(say('Column "{column}" cannot be written here', column=name))
        rejected: list[RejectedValue] = []
        values: list[list[Any]] = []
        for index, row in enumerate(request.rows):
            converted: list[Any] = []
            for name, text in zip(request.columns, row, strict=True):
                try:
                    converted.append(_checked_value(facts, name, text))
                except ValueError:
                    shown = None if text is None else text[:_SHOWN]
                    rejected.append(RejectedValue(row=index, column=name, value=shown))
            values.append(converted)
        if rejected:
            return ValuesRejected(cells=rejected)

        async def work(transaction: Transaction) -> None:
            transaction.mutations.append(
                {"insert": {"table": facts.mutation_name, "columns": list(request.columns), "values": values}}
            )

        await self._session.read_write(facts.instance, facts.database, work)
        return RowsInserted(inserted=len(values))

    async def delete_rows(self, request: DeleteRowsRequest) -> DeleteRowsResult:
        """Each row read again and compared, then deleted by its key; Spanner
        deletes interleaved rows of a cascading child with it."""
        facts = await self._facts(request.node_id)
        targets = [named(facts, handle) for handle in request.row_handles]

        async def work(transaction: Transaction) -> None:
            for target in targets:
                current = await _current(transaction, facts, target.key)
                if current is None or version_of(current) != target.version:
                    raise RowConflict()
            transaction.mutations.append(
                {"delete": {"table": facts.mutation_name, "keySet": {"keys": [target.key for target in targets]}}}
            )

        await self._session.read_write(facts.instance, facts.database, work)
        return DeleteRowsResult(deleted=len(targets))
