"""Atomic row and column changes for a Parquet file (D551).

A Parquet file has no in-place update: a columnar container is rewritten
whole. The rewrite streams the old file in batches and writes the new one
beside it, then publishes in one step against the version that was read —
the same staged publish a delimited file's edit uses (D51), so a refused or
interrupted rewrite leaves the file as it was. Nothing is held whole: the
batch is the unit, so a file of any size is rewritten in bounded memory.
Values arrive as canonical text and are read back as the column's declared
Arrow type (`arrow.read_value`); a value the type cannot hold is refused by
name and nothing is written.
"""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING, Any

lazy import pyarrow as pa
lazy import pyarrow.compute as pc
lazy import pyarrow.parquet as pq

from app.adapters.column_changes import (
    AddColumnRequest,
    ColumnChangeResult,
    ColumnNullabilityRequest,
    ColumnTypeBlocked,
    ColumnTypeChanged,
    ColumnTypeChangeResult,
    ColumnTypeRequest,
    DropColumnRequest,
    NullabilityBlocked,
    NullabilityChanged,
    RenameColumnRequest,
)
from app.adapters.explorer.arrow import editable_type, encoder, read_value
from app.adapters.explorer.handles import decode_handle, encode_handle
from app.adapters.explorer.parquet import MAX_COLUMNS, NotParquet
from app.adapters.explorer.storage import Place, Storage, VersionChanged
from app.adapters.relation import ColumnTypeOption
from app.adapters.update import (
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
    RowsInserted,
    UpdateCellRequest,
    UpdateCellResult,
    UpdateCellsRequest,
    UpdateCellsResult,
    UpdatedRow,
    ValuesRejected,
)
from app.core.translation import say

if TYPE_CHECKING:
    from pyarrow import DataType

# One batch is the unit of the rewrite: bounded memory at any file size,
# and one row group per batch when written (the export writer's own size).
BATCH_ROWS = 65_536
# Counting rows in the way of a type or nullability change stops here, the
# ceiling the other sources count to (D37): past it the count is a floor.
BLOCKED_CEILING = 1000
_SHOWN = 40


@dataclass(frozen=True)
class ParquetColumnType:
    """One type a column may be added as, or changed to, told by code."""

    code: str
    title: str
    # Quoted, type-checking only: dataclasses resolve annotations when the
    # class is made, which would load the driver with the type.
    arrow: DataType

    @property
    def sql(self) -> str:
        return str(self.arrow)


# The vocabulary is deliberately small scalars (D27): a fixed-width decimal
# or a nested type would need typed parameters the request does not carry.
@cache
def _column_types() -> tuple[ParquetColumnType, ...]:
    return (
        ParquetColumnType("text", "Text", pa.string()),
        ParquetColumnType("integer", "Integer", pa.int64()),
        ParquetColumnType("float", "Float", pa.float64()),
        ParquetColumnType("boolean", "Boolean", pa.bool_()),
        ParquetColumnType("date", "Date", pa.date32()),
        ParquetColumnType("timestamp", "Timestamp", pa.timestamp("us")),
        ParquetColumnType("binary", "Binary", pa.binary()),
    )


def type_options() -> list[ColumnTypeOption]:
    """The closed type vocabulary a Parquet column may take (D27)."""
    return [
        ColumnTypeOption(code=option.code, title=option.title, sql=option.sql)
        for option in _column_types()
    ]


def _option(code: str) -> ParquetColumnType | None:
    return next((option for option in _column_types() if option.code == code), None)


class ExplorerParquetChanges:
    """Row and column changes for one Parquet file at a time, synchronously.

    The facade's async methods run these on a worker thread. Every change
    is one streaming rewrite (see the module), so an edit, an insert of
    rows and a column change cost the same whole-file pass.
    """

    def __init__(self, storage: Storage) -> None:
        self._storage = storage

    # --- rows ---------------------------------------------------------------

    def update_cell(self, place: Place, request: UpdateCellRequest) -> UpdateCellResult:
        schema, rows, version = self._schema(place)
        position = self._positions([request.row_handle], version, rows)[0]
        index = self._column_index(schema, request.column)
        value = self._parsed(schema, index, request.value)
        new_version, captured = self._rewrite(
            place, out_schema=schema, edits={position: {index: value}}, capture=frozenset({position})
        )
        return UpdateCellResult(
            values=captured[position], row_handle=encode_handle(position, new_version)
        )

    def update_cells(self, place: Place, request: UpdateCellsRequest) -> UpdateCellsResult:
        schema, rows, version = self._schema(place)
        positions = [
            self._positions([edit.row_handle], version, rows)[0] for edit in request.rows
        ]
        edits: dict[int, dict[int, Any]] = {}
        rejected: list[RejectedCell] = []
        for at, edit in enumerate(request.rows):
            changes: dict[int, Any] = {}
            for cell in edit.cells:
                try:
                    index = self._column_index(schema, cell.column)
                    changes[index] = self._parsed(schema, index, cell.value)
                except ValueError:
                    rejected.append(RejectedCell(row=at, column=cell.column))
            edits[positions[at]] = changes
        if rejected:
            return CellsRejected(cells=rejected)
        new_version, captured = self._rewrite(
            place, out_schema=schema, edits=edits, capture=frozenset(positions)
        )
        return CellsUpdated(
            rows=[
                UpdatedRow(
                    values=captured[position],
                    row_handle=encode_handle(position, new_version),
                )
                for position in positions
            ]
        )

    def insert_row(self, place: Place, request: InsertRowRequest) -> InsertRowResult:
        schema, rows, _version = self._schema(place)
        row = self._new_row(schema, request)
        new_version, _captured = self._rewrite(place, out_schema=schema, appends=[row])
        return InsertRowResult(
            values=_encode_row(schema, row), row_handle=encode_handle(rows, new_version)
        )

    def insert_rows(self, place: Place, request: InsertRowsRequest) -> InsertRowsResult:
        schema, _rows, _version = self._schema(place)
        indexes = [self._column_index(schema, name) for name in request.columns]
        missing = [
            index
            for index, field in enumerate(schema)
            if index not in indexes and not field.nullable
        ]
        appended: list[list[Any]] = []
        rejected: list[RejectedValue] = []
        for at, incoming in enumerate(request.rows):
            row: list[Any] = [None] * len(schema)
            for index, text in zip(indexes, incoming, strict=True):
                try:
                    row[index] = self._parsed(schema, index, text)
                except ValueError:
                    rejected.append(
                        RejectedValue(
                            row=at,
                            column=schema.field(index).name,
                            value=None if text is None else text[:100],
                        )
                    )
            for index in missing:
                rejected.append(
                    RejectedValue(row=at, column=schema.field(index).name, value=None)
                )
            appended.append(row)
        if rejected:
            return ValuesRejected(cells=rejected)
        self._rewrite(place, out_schema=schema, appends=appended)
        return RowsInserted(inserted=len(appended))

    def delete_rows(self, place: Place, request: DeleteRowsRequest) -> DeleteRowsResult:
        schema, rows, version = self._schema(place)
        positions = self._positions(request.row_handles, version, rows)
        if len(set(positions)) != len(positions):
            raise ValueError(say("A row may be deleted only once"))
        self._rewrite(place, out_schema=schema, deletions=frozenset(positions))
        return DeleteRowsResult(deleted=len(positions))

    # --- columns ------------------------------------------------------------

    def add_column(self, place: Place, request: AddColumnRequest) -> ColumnChangeResult:
        schema, rows, _version = self._schema(place)
        if request.name in schema.names:
            raise ValueError(
                say('File already has a column named "{name}"', name=request.name)
            )
        option = _option(request.type_code)
        if option is None:
            raise ValueError(
                say('This file cannot add a column of type "{code}"', code=request.type_code)
            )
        if not request.nullable and rows > 0:
            raise ValueError(
                say("A column that may not be empty can be added only to an empty file")
            )
        field = pa.field(request.name, option.arrow, nullable=request.nullable)
        out_schema = pa.schema([*schema, field], metadata=schema.metadata)

        def transform(table: pa.Table) -> pa.Table:
            return table.append_column(
                field, pa.array([None] * table.num_rows, type=field.type)
            )

        self._rewrite(place, out_schema=out_schema, transform=transform)
        return ColumnChangeResult(name=request.name)

    def drop_column(self, place: Place, request: DropColumnRequest) -> ColumnChangeResult:
        schema, _rows, _version = self._schema(place)
        index = self._column_index(schema, request.name)
        if len(schema) == 1:
            raise ValueError(say("A Parquet file must keep at least one column"))
        out_schema = pa.schema(
            [field for at, field in enumerate(schema) if at != index],
            metadata=schema.metadata,
        )

        def transform(table: pa.Table) -> pa.Table:
            return table.remove_column(index)

        self._rewrite(place, out_schema=out_schema, transform=transform)
        return ColumnChangeResult(name=request.name)

    def rename_column(self, place: Place, request: RenameColumnRequest) -> ColumnChangeResult:
        schema, _rows, _version = self._schema(place)
        index = self._column_index(schema, request.name)
        if request.new_name in schema.names:
            raise ValueError(
                say('File already has a column named "{name}"', name=request.new_name)
            )
        field = schema.field(index)
        renamed = pa.field(
            request.new_name, field.type, nullable=field.nullable, metadata=field.metadata
        )
        out_schema = _replaced_field(schema, index, renamed)

        def transform(table: pa.Table) -> pa.Table:
            return pa.Table.from_arrays(list(table.columns), schema=out_schema)

        self._rewrite(place, out_schema=out_schema, transform=transform)
        return ColumnChangeResult(name=request.new_name)

    def change_column_nullability(
        self, place: Place, request: ColumnNullabilityRequest
    ) -> NullabilityBlocked | NullabilityChanged:
        schema, _rows, _version = self._schema(place)
        index = self._column_index(schema, request.name)
        field = schema.field(index)
        if field.nullable == request.nullable:
            raise ValueError(
                say("The column already accepts rows with no value")
                if request.nullable
                else say("The column already requires a value in every row")
            )
        if not request.nullable:
            found, exact = self._count_nulls(place, field.name)
            if found:
                return NullabilityBlocked(
                    name=field.name, rows_without_value=found, exact=exact
                )
        changed = pa.field(
            field.name, field.type, nullable=request.nullable, metadata=field.metadata
        )
        out_schema = _replaced_field(schema, index, changed)

        def transform(table: pa.Table) -> pa.Table:
            return pa.Table.from_arrays(list(table.columns), schema=out_schema)

        self._rewrite(place, out_schema=out_schema, transform=transform)
        return NullabilityChanged(name=field.name, nullable=request.nullable)

    def change_column_type(
        self, place: Place, request: ColumnTypeRequest
    ) -> ColumnTypeChangeResult:
        schema, _rows, _version = self._schema(place)
        index = self._column_index(schema, request.name)
        field = schema.field(index)
        option = _option(request.type_code)
        if option is None:
            raise ValueError(say('Unknown column type "{code}"', code=request.type_code))
        if option.sql == str(field.type):
            raise ValueError(
                say('The column already has type "{sql}"', sql=option.sql)
            )
        try:
            # An empty cast asks whether a conversion exists at all, without
            # reading a row: no pathway is a request wrong about the type,
            # while rows the target cannot read are the counted answer.
            pc.cast(pa.array([], type=field.type), option.arrow, safe=True)
        except pa.ArrowException:
            raise ValueError(
                say(
                    "A column of type {current} cannot become {target}",
                    current=str(field.type),
                    target=option.sql,
                )
            ) from None
        found, exact = self._count_unconvertible(place, field, option.arrow)
        if found:
            return ColumnTypeBlocked(name=field.name, rows_not_convertible=found, exact=exact)
        changed = pa.field(
            field.name, option.arrow, nullable=field.nullable, metadata=field.metadata
        )
        out_schema = _replaced_field(schema, index, changed)
        target_type = option.arrow

        def transform(table: pa.Table) -> pa.Table:
            return table.set_column(
                index, changed, pc.cast(table.column(index), target_type, safe=True)
            )

        self._rewrite(place, out_schema=out_schema, transform=transform)
        return ColumnTypeChanged(name=field.name, type_sql=option.sql)

    # --- reading the schema and version -------------------------------------

    def _schema(self, place: Place) -> tuple[pa.Schema, int, str]:
        version = self._storage.version(place)
        with self._storage.local_file(place) as path, _opened(path) as source:
            schema: pa.Schema = source.schema_arrow
            if len(schema) > MAX_COLUMNS:
                raise ValueError(
                    say(
                        "This file has more than {count} columns, "
                        "which is more than one page may carry",
                        count=MAX_COLUMNS,
                    )
                )
            rows = int(source.metadata.num_rows)
        if self._storage.version(place) != version:
            raise RowConflict
        return schema, rows, version

    @staticmethod
    def _column_index(schema: pa.Schema, name: str) -> int:
        index = int(schema.get_field_index(name))
        if index < 0:
            raise ValueError(say('File has no column "{name}"', name=name))
        return index

    @staticmethod
    def _positions(handles: list[str], version: str, rows: int) -> list[int]:
        positions: list[int] = []
        for handle in handles:
            position, seen = decode_handle(handle)
            if seen != version or position >= rows:
                raise RowConflict
            positions.append(position)
        return positions

    @staticmethod
    def _parsed(schema: pa.Schema, index: int, text: str | None) -> Any:
        field = schema.field(index)
        if text is None:
            if not field.nullable:
                raise ValueError(
                    say('Column "{name}" may not be empty', name=field.name)
                )
            return None
        if not editable_type(field.type):
            raise ValueError(
                say(
                    'Column "{name}" cannot be changed: its type is not one '
                    "this source can write",
                    name=field.name,
                )
            )
        try:
            value = read_value(text, field.type)
        except (ValueError, ArithmeticError, OverflowError):
            raise ValueError(
                say(
                    "{name} does not read as {type}: {value}",
                    name=field.name,
                    type=str(field.type),
                    value=text if len(text) <= _SHOWN else f"{text[:_SHOWN]}…",
                )
            ) from None
        if value is None and not field.nullable:
            raise ValueError(say('Column "{name}" may not be empty', name=field.name))
        return value

    def _new_row(self, schema: pa.Schema, request: InsertRowRequest) -> list[Any]:
        row: list[Any] = [None] * len(schema)
        supplied: dict[int, Any] = {}
        for item in request.values:
            index = self._column_index(schema, item.column)
            supplied[index] = self._parsed(schema, index, item.value)
        for index, field in enumerate(schema):
            if index in supplied:
                row[index] = supplied[index]
            elif not field.nullable:
                raise ValueError(
                    say('Column "{name}" needs a value', name=field.name)
                )
        return row

    # --- counting rows in the way -------------------------------------------

    def _count_nulls(self, place: Place, column: str) -> tuple[int, bool]:
        found = 0
        with self._storage.local_file(place) as path, _opened(path) as source:
            for batch in source.iter_batches(batch_size=BATCH_ROWS, columns=[column]):
                found += int(batch.column(0).null_count)
                if found > BLOCKED_CEILING:
                    return BLOCKED_CEILING, False
        return found, True

    def _count_unconvertible(
        self, place: Place, field: pa.Field, target: pa.DataType
    ) -> tuple[int, bool]:
        failed = 0
        with self._storage.local_file(place) as path, _opened(path) as source:
            for batch in source.iter_batches(batch_size=BATCH_ROWS, columns=[field.name]):
                values = batch.column(0)
                try:
                    pc.cast(values, target, safe=True)
                    continue
                except pa.ArrowException:
                    pass
                for value in values.to_pylist():
                    if value is None:
                        continue
                    try:
                        pc.cast(pa.array([value], type=field.type), target, safe=True)
                    except pa.ArrowException:
                        failed += 1
                        if failed > BLOCKED_CEILING:
                            return BLOCKED_CEILING, False
        return failed, True

    # --- the streaming rewrite ----------------------------------------------

    def _rewrite(
        self,
        place: Place,
        *,
        out_schema: pa.Schema,
        transform: Callable[[pa.Table], pa.Table] | None = None,
        edits: dict[int, dict[int, Any]] | None = None,
        deletions: frozenset[int] = frozenset(),
        appends: list[list[Any]] | None = None,
        capture: frozenset[int] = frozenset(),
    ) -> tuple[str, dict[int, list[str | None]]]:
        version = self._storage.version(place)
        with (
            self._storage.local_file(place) as path,
            self._storage.staged(place, prefix=".parquet-edit-") as staged,
        ):
            captured = _stream(
                path,
                staged,
                out_schema=out_schema,
                transform=transform,
                edits=edits or {},
                deletions=deletions,
                appends=appends or [],
                capture=capture,
            )
            try:
                self._storage.publish(
                    staged, place, replace=True, expected_version=version
                )
            except VersionChanged:
                raise RowConflict from None
        return self._storage.version(place), captured


def _replaced_field(schema: pa.Schema, index: int, field: pa.Field) -> pa.Schema:
    return pa.schema(
        [field if at == index else existing for at, existing in enumerate(schema)],
        metadata=schema.metadata,
    )


def _encode_row(schema: pa.Schema, row: list[Any]) -> list[str | None]:
    return [encoder(field.type)(value) for field, value in zip(schema, row, strict=True)]


def _stream(
    path: Path,
    staged: Path,
    *,
    out_schema: pa.Schema,
    transform: Callable[[pa.Table], pa.Table] | None,
    edits: dict[int, dict[int, Any]],
    deletions: frozenset[int],
    appends: list[list[Any]],
    capture: frozenset[int],
) -> dict[int, list[str | None]]:
    """Stream `path` to `staged`, applying one kind of change. Blocking."""
    captured: dict[int, list[str | None]] = {}
    encoders = [encoder(field.type) for field in out_schema]
    try:
        with path.open("rb") as handle:
            try:
                source = pq.ParquetFile(handle)
            except Exception:
                raise NotParquet(say("This file is not a Parquet file")) from None
            writer = pq.ParquetWriter(staged, out_schema, compression="snappy")
            try:
                position = 0
                for batch in source.iter_batches(batch_size=BATCH_ROWS):
                    original = batch.num_rows
                    table = pa.Table.from_batches([batch])
                    if transform is not None:
                        table = transform(table)
                    elif edits or deletions:
                        table, found = _apply_rows(
                            table, position, edits, deletions, capture, encoders
                        )
                        captured.update(found)
                    if table.num_rows:
                        writer.write_table(table)
                    position += original
                for start in range(0, len(appends), BATCH_ROWS):
                    chunk = appends[start : start + BATCH_ROWS]
                    writer.write_table(
                        pa.table(
                            [
                                pa.array(
                                    [row[at] for row in chunk], type=field.type
                                )
                                for at, field in enumerate(out_schema)
                            ],
                            schema=out_schema,
                        )
                    )
                writer.close()
            except BaseException:
                try:
                    writer.close()
                except Exception:
                    pass
                raise
    except (NotParquet, RowConflict):
        raise
    except OSError:
        raise ValueError(say("This Parquet file could not be rewritten")) from None
    except pa.ArrowException:
        raise NotParquet(say("This file is not a Parquet file")) from None
    return captured


def _apply_rows(
    table: pa.Table,
    start: int,
    edits: dict[int, dict[int, Any]],
    deletions: frozenset[int],
    capture: frozenset[int],
    encoders: list[Callable[[Any], str | None]],
) -> tuple[pa.Table, dict[int, list[str | None]]]:
    count = table.num_rows
    local_edits = {
        at - start: changes
        for at, changes in edits.items()
        if start <= at < start + count
    }
    erased = {at - start for at in deletions if start <= at < start + count}
    if not local_edits and not erased:
        return table, {}
    columns: dict[int, list[Any]] = {}
    for local, changes in local_edits.items():
        for index, value in changes.items():
            if index not in columns:
                columns[index] = table.column(index).to_pylist()
            columns[index][local] = value
    for index, values in columns.items():
        field = table.schema.field(index)
        table = table.set_column(index, field, pa.array(values, type=field.type))
    found: dict[int, list[str | None]] = {}
    for at in capture:
        if start <= at < start + count and at - start not in erased:
            local = at - start
            found[at] = [
                encoders[index](table.column(index).to_pylist()[local])
                for index in range(table.num_columns)
            ]
    if erased:
        table = table.filter(
            pa.array([at not in erased for at in range(count)])
        )
    return table, found


@contextmanager
def _opened(path: Path) -> Iterator[Any]:
    with path.open("rb") as handle:
        try:
            source = pq.ParquetFile(handle)
        except Exception:
            raise NotParquet(say("This file is not a Parquet file")) from None
        yield source
