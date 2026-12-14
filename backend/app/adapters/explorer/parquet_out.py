"""Rows written out as a Parquet file, each value read back as its column's type (D547).

Values arrive as canonical text (D23); the column's category and the spelling
of its type say what to read them as. A value that does not read is refused by
name rather than written as null or as text: the file is typed, and a column's
type is fixed once its first row group is written.
"""

import io
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time
from decimal import Decimal, InvalidOperation
from typing import TYPE_CHECKING, Any, Final

lazy import pyarrow as pa
lazy import pyarrow.parquet as pq

from app.adapters.relation import ColumnType
from app.adapters.table_files import FileColumn, register_parquet_writer
from app.core.translation import say

if TYPE_CHECKING:
    from pyarrow import DataType

ROW_GROUP_ROWS: Final = 65_536
ROW_GROUP_TEXT_BYTES: Final = 64 * 1024 * 1024
SHOWN_VALUE: Final = 40

_INTEGERS: Final = frozenset({
    "tinyint", "smallint", "mediumint", "int", "integer", "bigint",
    "int1", "int2", "int4", "int8", "int16", "int32", "int64",
    "uint8", "uint16", "uint32", "utinyint", "usmallint", "uinteger",
    "serial", "smallserial", "bigserial", "serial2", "serial4", "serial8",
    "year", "counter", "long",
})
_UNSIGNED_64: Final = frozenset({"uint64", "ubigint"})
_FLOATS: Final = frozenset({
    "real", "float", "double", "double precision", "float4", "float8",
    "float32", "float64",
})
_TRUE: Final = frozenset({"true", "t", "1"})
_FALSE: Final = frozenset({"false", "f", "0"})
_WRAPPERS: Final = re.compile(r"^(nullable|lowcardinality)\((.*)\)$")


class Unreadable(ValueError):
    """A value its column's type cannot hold."""


Reader = Callable[[str], Any]


@dataclass
class _Column:
    name: str
    # Quoted, type-checking only: dataclasses resolve annotations when the
    # class is made, which would load the driver with the type.
    arrow: DataType
    read: Reader
    # A timestamp's zone is decided by its first value (D547).
    moment: bool = False
    values: list[Any] = field(default_factory=list)


def base_name(sql: str) -> str:
    """A type's spelling without its wrappers and arguments, lower case."""
    name = sql.strip().lower()
    while (wrapped := _WRAPPERS.match(name)) is not None:
        name = wrapped.group(2).strip()
    return name.split("(", 1)[0].strip()


def arrow_type(type_: ColumnType) -> tuple[pa.DataType, Reader]:
    """What a column is written as, and how one of its values is read back."""
    name = base_name(type_.sql)
    match type_.category:
        case "boolean":
            return pa.bool_(), _boolean
        case "number":
            return _number(type_, name)
        case "datetime":
            if name in ("date", "date32"):
                return pa.date32(), date.fromisoformat
            if name in ("time", "time without time zone"):
                return pa.time64("us"), _time
            if name in ("timetz", "time with time zone"):
                return pa.string(), str
            return pa.timestamp("us"), _moment
        case "binary":
            return pa.binary(), _binary
        case _:
            return pa.string(), str


def _number(type_: ColumnType, name: str) -> tuple[pa.DataType, Reader]:
    if type_.precision is not None and 0 < type_.precision <= 76:
        precision, scale = type_.precision, type_.scale or 0
        if 0 <= scale <= precision:
            arrow = (
                pa.decimal128(precision, scale)
                if precision <= 38
                else pa.decimal256(precision, scale)
            )
            return arrow, _decimal(precision, scale)
    if name in _UNSIGNED_64 or (name == "bigint" and "unsigned" in type_.sql.lower()):
        return pa.uint64(), _integer(0, 2**64 - 1)
    if name in _INTEGERS:
        return pa.int64(), _integer(-(2**63), 2**63 - 1)
    if name in _FLOATS:
        return pa.float64(), float
    # A number of no stated precision: a double would round an exact
    # `numeric` holding money in a file that claims to be typed.
    return pa.string(), str


def _boolean(text: str) -> bool:
    lowered = text.strip().lower()
    if lowered in _TRUE:
        return True
    if lowered in _FALSE:
        return False
    raise ValueError(text)


def _integer(low: int, high: int) -> Reader:
    def read(text: str) -> int:
        value = int(text.strip())
        if not low <= value <= high:
            raise ValueError(text)
        return value

    return read


def _decimal(precision: int, scale: int) -> Reader:
    step = Decimal(1).scaleb(-scale)

    def read(text: str) -> Decimal:
        try:
            value = Decimal(text.strip())
        except InvalidOperation:
            raise ValueError(text) from None
        if not value.is_finite():
            raise ValueError(text)
        exact = value.quantize(step)
        if exact != value or len(exact.as_tuple().digits) > precision:
            raise ValueError(text)
        return exact

    return read


def _time(text: str) -> time:
    value = time.fromisoformat(text.strip())
    if value.tzinfo is not None:
        raise ValueError(text)
    return value


def _moment(text: str) -> datetime:
    return datetime.fromisoformat(text.strip())


def _binary(text: str) -> bytes:
    if not text.startswith(("0x", "0X")):
        raise ValueError(text)
    return bytes.fromhex(text[2:])


def unique_names(names: list[str]) -> list[str]:
    """Headings a Parquet reader accepts: none empty, none twice."""
    taken: set[str] = set()
    unique: list[str] = []
    for position, name in enumerate(names, start=1):
        candidate = name or f"column_{position}"
        suffix = 2
        stem = candidate
        while candidate in taken:
            candidate = f"{stem}_{suffix}"
            suffix += 1
        taken.add(candidate)
        unique.append(candidate)
    return unique


class _Sink(io.RawIOBase):
    """Where pyarrow writes; drained after every row group."""

    def __init__(self) -> None:
        super().__init__()
        self._held = bytearray()
        self._position = 0

    def writable(self) -> bool:
        return True

    def write(self, data: Any) -> int:
        chunk = bytes(data)
        self._held += chunk
        self._position += len(chunk)
        return len(chunk)

    def tell(self) -> int:
        return self._position

    def drain(self) -> bytes:
        drained = bytes(self._held)
        self._held.clear()
        return drained


class ParquetRows:
    """One Parquet file written from batches of canonical text."""

    def __init__(self, columns: list[FileColumn]) -> None:
        names = unique_names([column.name for column in columns])
        self._columns = [
            _Column(name, *arrow_type(column.type))
            for name, column in zip(names, columns, strict=True)
        ]
        self._headings = [column.name for column in columns]
        self._sink = _Sink()
        self._writer: pq.ParquetWriter | None = None
        self._held_rows = 0
        self._held_bytes = 0
        self._row = 0

    def add(self, rows: list[list[str | None]]) -> bytes:
        for row in rows:
            self._row += 1
            if len(row) != len(self._columns):
                raise ValueError("The source returned an invalid export row")
            for column, heading, text in zip(self._columns, self._headings, row, strict=True):
                column.values.append(None if text is None else self._read(column, heading, text))
                self._held_bytes += 0 if text is None else len(text)
            self._held_rows += 1
        if self._held_rows >= ROW_GROUP_ROWS or self._held_bytes >= ROW_GROUP_TEXT_BYTES:
            self._flush()
        return self._sink.drain()

    def finish(self) -> bytes:
        self._flush()
        # A file of no rows still states its columns.
        writer = self._writer or self._open(self._schema())
        writer.close()
        return self._sink.drain()

    def _read(self, column: _Column, heading: str, text: str) -> Any:
        try:
            value = column.read(text)
        except (ValueError, ArithmeticError):
            raise self._refusal(column, heading, text) from None
        if isinstance(value, datetime):
            return self._placed(column, heading, text, value)
        return value

    def _placed(self, column: _Column, heading: str, text: str, value: datetime) -> datetime:
        aware = value.tzinfo is not None
        if not column.moment:
            column.moment = True
            if aware and self._writer is None:
                column.arrow = pa.timestamp("us", tz="UTC")
        if aware != (column.arrow.tz is not None):
            raise self._refusal(column, heading, text)
        return value.astimezone(UTC) if aware else value

    def _refusal(self, column: _Column, heading: str, text: str) -> Unreadable:
        shown = text if len(text) <= SHOWN_VALUE else f"{text[:SHOWN_VALUE]}…"
        return Unreadable(
            say(
                "{column} in row {row} does not read as {type}: {value}. CSV keeps it as text",
                column=heading,
                row=self._row,
                type=str(column.arrow),
                value=shown,
            )
        )

    def _schema(self) -> pa.Schema:
        return pa.schema([pa.field(column.name, column.arrow) for column in self._columns])

    def _open(self, schema: pa.Schema) -> pq.ParquetWriter:
        self._writer = pq.ParquetWriter(self._sink, schema, compression="snappy")
        return self._writer

    def _flush(self) -> None:
        if self._held_rows == 0:
            return
        schema = self._schema()
        table = pa.table(
            [pa.array(column.values, type=column.arrow) for column in self._columns],
            schema=schema,
        )
        (self._writer or self._open(schema)).write_table(table)
        for column in self._columns:
            column.values = []
        self._held_rows = 0
        self._held_bytes = 0


register_parquet_writer(ParquetRows)
