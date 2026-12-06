import io
from datetime import UTC, date, datetime, time
from decimal import Decimal

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from app.adapters.explorer.parquet_out import arrow_type, base_name, unique_names
from app.adapters.relation import ColumnType, TypeCategory
from app.adapters.table_files import FileColumn, parquet_writer


def kind(sql: str, category: TypeCategory, **declared: int) -> ColumnType:
    return ColumnType(sql=sql, category=category, **declared)


def written(columns: list[FileColumn], *batches: list[list[str | None]]) -> pa.Table:
    writer = parquet_writer(columns)
    body = b"".join(writer.add(rows) for rows in batches) + writer.finish()
    return pq.read_table(io.BytesIO(body))


@pytest.mark.parametrize(
    ("column", "expected"),
    [
        (kind("boolean", "boolean"), pa.bool_()),
        (kind("integer", "number"), pa.int64()),
        (kind("Nullable(Int32)", "number"), pa.int64()),
        (kind("INT64", "number"), pa.int64()),
        (kind("bigint(20) unsigned", "number"), pa.uint64()),
        (kind("UInt64", "number"), pa.uint64()),
        (kind("double precision", "number"), pa.float64()),
        (kind("FLOAT64", "number"), pa.float64()),
        (kind("numeric(12,3)", "number", precision=12, scale=3), pa.decimal128(12, 3)),
        (kind("Decimal(50, 4)", "number", precision=50, scale=4), pa.decimal256(50, 4)),
        # No stated precision: a double would round money.
        (kind("numeric", "number"), pa.string()),
        (kind("Int128", "number"), pa.string()),
        (kind("date", "datetime"), pa.date32()),
        (kind("time without time zone", "datetime"), pa.time64("us")),
        (kind("time with time zone", "datetime"), pa.string()),
        (kind("timestamptz", "datetime"), pa.timestamp("us")),
        (kind("bytea", "binary"), pa.binary()),
        (kind("jsonb", "json"), pa.string()),
        (kind("uuid", "uuid"), pa.string()),
        (kind("integer[]", "array"), pa.string()),
    ],
)
def test_a_column_is_written_as_its_category_and_spelling_say(
    column: ColumnType, expected: pa.DataType
) -> None:
    assert arrow_type(column)[0] == expected


def test_a_spelling_is_read_without_its_wrappers_and_arguments() -> None:
    assert base_name("LowCardinality(Nullable(String))") == "string"
    assert base_name(" VARCHAR(20) ") == "varchar"


def test_every_kind_of_value_reads_back_as_itself() -> None:
    columns = [
        FileColumn(name="ok", type=kind("boolean", "boolean")),
        FileColumn(name="n", type=kind("bigint", "number")),
        FileColumn(name="x", type=kind("real", "number")),
        FileColumn(name="day", type=kind("date", "datetime")),
        FileColumn(name="at", type=kind("time", "datetime")),
        FileColumn(name="raw", type=kind("bytea", "binary")),
        FileColumn(name="doc", type=kind("jsonb", "json")),
    ]

    table = written(
        columns,
        [["t", "-9223372036854775808", "NaN", "2026-12-06", "13:45:00.25", "0xCAFE", '{"a":1}']],
        [["false", None, "1e-3", None, None, "0x", None]],
    )

    first, second = table.to_pylist()
    assert first["ok"] is True and second["ok"] is False
    assert first["n"] == -(2**63) and second["n"] is None
    assert first["x"] != first["x"]  # NaN
    assert second["x"] == 0.001
    assert first["day"] == date(2026, 12, 6)
    assert first["at"] == time(13, 45, 0, 250000)
    assert (first["raw"], second["raw"]) == (b"\xca\xfe", b"")
    assert first["doc"] == '{"a":1}'


def test_moments_with_an_offset_are_written_in_utc() -> None:
    column = FileColumn(name="at", type=kind("TIMESTAMP", "datetime"))

    table = written([column], [[None], ["2026-12-06T12:00:00+02:00"], ["2026-12-06 11:00:00Z"]])

    assert table.schema.field("at").type == pa.timestamp("us", tz="UTC")
    assert table.column("at").to_pylist() == [
        None,
        datetime(2026, 12, 6, 10, tzinfo=UTC),
        datetime(2026, 12, 6, 11, tzinfo=UTC),
    ]


def test_moments_without_one_stay_without_one() -> None:
    column = FileColumn(name="at", type=kind("timestamp", "datetime"))

    table = written([column], [["2026-12-06T12:00:00.123456789"]])

    assert table.schema.field("at").type == pa.timestamp("us")
    # Finer than a microsecond is cut to one.
    assert table.column("at").to_pylist() == [datetime(2026, 12, 6, 12, 0, 0, 123456)]


def test_a_column_mixing_moments_with_and_without_an_offset_is_refused() -> None:
    writer = parquet_writer([FileColumn(name="at", type=kind("timestamp", "datetime"))])

    with pytest.raises(ValueError, match=r"at in row 2 does not read as timestamp\[us\]"):
        writer.add([["2026-12-06T12:00:00"], ["2026-12-06T12:00:00+00:00"]])


@pytest.mark.parametrize(
    ("column", "text"),
    [
        (kind("integer", "number"), "1.5"),
        (kind("integer", "number"), "9223372036854775808"),
        (kind("UInt64", "number"), "-1"),
        (kind("numeric(5,2)", "number", precision=5, scale=2), "1.005"),
        (kind("numeric(5,2)", "number", precision=5, scale=2), "1000.00"),
        (kind("numeric(5,2)", "number", precision=5, scale=2), "NaN"),
        (kind("boolean", "boolean"), "maybe"),
        (kind("date", "datetime"), "2026-12-06T00:00:00"),
        (kind("timestamp", "datetime"), "infinity"),
        (kind("bytea", "binary"), "\\xcafe"),
    ],
)
def test_a_value_its_type_cannot_hold_is_named(column: ColumnType, text: str) -> None:
    writer = parquet_writer([FileColumn(name="value", type=column)])

    with pytest.raises(ValueError, match=r"value in row 1 does not read as .*CSV keeps it as text"):
        writer.add([[text]])


def test_a_long_value_is_cut_where_it_is_named() -> None:
    writer = parquet_writer([FileColumn(name="n", type=kind("int", "number"))])

    with pytest.raises(ValueError) as refused:
        writer.add([["x" * 100]])

    assert f"{'x' * 40}…" in str(refused.value)
    assert "x" * 41 not in str(refused.value)


def test_headings_are_made_unique_and_none_is_empty() -> None:
    assert unique_names(["id", "", "id", "id_2", "id"]) == ["id", "column_2", "id_2", "id_2_2", "id_3"]


def test_a_file_of_no_rows_still_states_its_columns() -> None:
    columns = [
        FileColumn(name="id", type=kind("integer", "number")),
        FileColumn(name="name", type=kind("text", "string")),
    ]

    table = written(columns)

    assert table.num_rows == 0
    assert table.schema.names == ["id", "name"]
    assert table.schema.field("id").type == pa.int64()


def test_a_row_of_the_wrong_width_is_refused() -> None:
    writer = parquet_writer([FileColumn(name="id", type=kind("text", "string"))])

    with pytest.raises(ValueError, match="invalid export row"):
        writer.add([["1", "2"]])


def test_decimals_keep_their_scale() -> None:
    column = FileColumn(
        name="price", type=kind("numeric(6,2)", "number", precision=6, scale=2)
    )

    table = written([column], [["12.5"], ["-0.01"], ["1E+2"]])

    assert table.column("price").to_pylist() == [
        Decimal("12.50"),
        Decimal("-0.01"),
        Decimal("100.00"),
    ]
