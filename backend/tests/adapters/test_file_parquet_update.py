from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from app.adapters.column_changes import (
    AddColumnRequest,
    ColumnNullabilityRequest,
    ColumnTypeBlocked,
    ColumnTypeRequest,
    DropColumnRequest,
    NullabilityBlocked,
    NullabilityChanged,
    RenameColumnRequest,
)
from app.adapters.explorer.fetch import ExplorerFetch
from app.adapters.explorer.update import ExplorerTableChanges
from app.adapters.fetch import FetchRequest, FetchResult
from app.adapters.file.storage import LocalStorage
from app.adapters.update import (
    CellEdit,
    CellsRejected,
    DeleteRowsRequest,
    InsertRowRequest,
    InsertRowsRequest,
    InsertValue,
    RowConflict,
    RowEdit,
    UpdateCellRequest,
    UpdateCellsRequest,
    ValuesRejected,
)

SEEN = datetime(2026, 8, 31, 12, 0, tzinfo=UTC)


def _people() -> pa.Table:
    schema = pa.schema(
        [
            pa.field("id", pa.int64(), nullable=False),
            pa.field("name", pa.string()),
            pa.field("score", pa.float64()),
            pa.field("active", pa.bool_()),
            pa.field("seen", pa.timestamp("us", tz="UTC")),
            pa.field("amount", pa.decimal128(10, 2)),
            pa.field("tags", pa.list_(pa.string())),
            pa.field(
                "place",
                pa.struct(
                    [
                        pa.field("city", pa.string()),
                        pa.field("zip", pa.int64(), nullable=False),
                    ]
                ),
            ),
            pa.field("blob", pa.binary()),
        ]
    )
    return pa.table(
        {
            "id": pa.array([1, 2, 3], type=pa.int64()),
            "name": pa.array(["Ada", "Grace", None]),
            "score": pa.array([1.5, 2.5, None], type=pa.float64()),
            "active": pa.array([True, False, True]),
            "seen": pa.array([SEEN, SEEN, None], type=pa.timestamp("us", tz="UTC")),
            "amount": pa.array(
                [Decimal("1.20"), Decimal("2.50"), None], type=pa.decimal128(10, 2)
            ),
            "tags": pa.array(
                [["north"], ["south", "coast"], []], type=pa.list_(pa.string())
            ),
            "place": pa.array(
                [
                    {"city": "Paris", "zip": 75001},
                    {"city": "Lyon", "zip": 69001},
                    {"city": None, "zip": 31000},
                ],
                type=schema.field("place").type,
            ),
            "blob": pa.array([b"\x01", b"\x02", None], type=pa.binary()),
        },
        schema=schema,
    )


@pytest.fixture
def source(tmp_path: Path) -> tuple[ExplorerFetch, ExplorerTableChanges, Path]:
    path = tmp_path / "people.parquet"
    pq.write_table(_people(), path)
    session = LocalStorage(tmp_path)
    return ExplorerFetch(session), ExplorerTableChanges(session), path


def _rows(path: Path) -> list[dict[str, object]]:
    return pq.read_table(path).to_pylist()


async def _page(fetch: ExplorerFetch) -> FetchResult:
    return await fetch.fetch(FetchRequest(node_id="people.parquet"))


async def test_a_parquet_page_carries_handles_and_declared_nullability(
    source: tuple[ExplorerFetch, ExplorerTableChanges, Path],
) -> None:
    fetch, _changes, _path = source
    result = await _page(fetch)

    assert result.update_supported is True
    assert result.insert_supported is True
    assert result.delete_supported is True
    assert all(handle is not None for handle in result.row_handles)
    by_name = {column.name: column for column in result.columns}
    assert by_name["id"].nullable is False
    assert by_name["id"].insert_required is True
    assert by_name["name"].nullable is True
    assert by_name["name"].editable is True
    assert result.rows[1] == [
        "2",
        "Grace",
        "2.5",
        "false",
        "2026-08-31T12:00:00+00:00",
        "2.50",
        '["south","coast"]',
        '{"city":"Lyon","zip":69001}',
        "0x02",
    ]


async def test_updates_typed_cells_and_issues_fresh_handles(
    source: tuple[ExplorerFetch, ExplorerTableChanges, Path],
) -> None:
    fetch, changes, path = source
    before = await _page(fetch)

    result = await changes.update_cell(
        UpdateCellRequest(
            node_id="people.parquet",
            row_handle=before.row_handles[1] or "",
            column="tags",
            value='["west"]',
        )
    )
    assert result.values[6] == '["west"]'
    assert result.row_handle != before.row_handles[1]
    assert _rows(path)[1]["tags"] == ["west"]

    page = await _page(fetch)
    amount = await changes.update_cell(
        UpdateCellRequest(
            node_id="people.parquet",
            row_handle=page.row_handles[0] or "",
            column="amount",
            value="3.75",
        )
    )
    assert amount.values[5] == "3.75"
    assert _rows(path)[0]["amount"] == Decimal("3.75")

    page = await _page(fetch)
    place = await changes.update_cell(
        UpdateCellRequest(
            node_id="people.parquet",
            row_handle=page.row_handles[0] or "",
            column="place",
            value='{"city":"Paris","zip":75002}',
        )
    )
    assert place.values[7] == '{"city":"Paris","zip":75002}'
    assert _rows(path)[0]["place"] == {"city": "Paris", "zip": 75002}


async def test_a_value_its_type_cannot_read_is_refused_and_nothing_is_written(
    source: tuple[ExplorerFetch, ExplorerTableChanges, Path],
) -> None:
    fetch, changes, path = source
    before = _rows(path)
    page = await _page(fetch)

    with pytest.raises(ValueError, match="does not read as int64"):
        await changes.update_cell(
            UpdateCellRequest(
                node_id="people.parquet",
                row_handle=page.row_handles[0] or "",
                column="id",
                value="abc",
            )
        )
    with pytest.raises(ValueError, match="may not be empty"):
        await changes.update_cell(
            UpdateCellRequest(
                node_id="people.parquet",
                row_handle=page.row_handles[0] or "",
                column="id",
                value=None,
            )
        )
    with pytest.raises(ValueError, match="does not read as decimal128"):
        await changes.update_cell(
            UpdateCellRequest(
                node_id="people.parquet",
                row_handle=page.row_handles[0] or "",
                column="amount",
                value="1.234",
            )
        )

    assert _rows(path) == before


async def test_pastes_a_block_atomically_and_rejects_the_whole_block(
    source: tuple[ExplorerFetch, ExplorerTableChanges, Path],
) -> None:
    fetch, changes, path = source
    page = await _page(fetch)

    landed = await changes.update_cells(
        UpdateCellsRequest(
            node_id="people.parquet",
            rows=[
                RowEdit(
                    row_handle=page.row_handles[0] or "",
                    cells=[CellEdit(column="name", value="Augusta")],
                ),
                RowEdit(
                    row_handle=page.row_handles[1] or "",
                    cells=[CellEdit(column="score", value="9.5")],
                ),
            ],
        )
    )
    assert landed.kind == "updated"
    assert _rows(path)[0]["name"] == "Augusta"
    assert _rows(path)[1]["score"] == 9.5

    before = _rows(path)
    page = await _page(fetch)
    refused = await changes.update_cells(
        UpdateCellsRequest(
            node_id="people.parquet",
            rows=[
                RowEdit(
                    row_handle=page.row_handles[0] or "",
                    cells=[CellEdit(column="name", value="Nope")],
                ),
                RowEdit(
                    row_handle=page.row_handles[1] or "",
                    cells=[CellEdit(column="id", value="abc")],
                ),
            ],
        )
    )

    assert isinstance(refused, CellsRejected)
    assert [(cell.row, cell.column) for cell in refused.cells] == [(1, "id")]
    assert _rows(path) == before


async def test_inserts_rows_and_refuses_one_without_a_required_value(
    source: tuple[ExplorerFetch, ExplorerTableChanges, Path],
) -> None:
    _fetch, changes, path = source

    inserted = await changes.insert_row(
        InsertRowRequest(
            node_id="people.parquet",
            values=[
                InsertValue(column="id", value="4"),
                InsertValue(column="name", value="Margaret"),
            ],
        )
    )
    assert inserted.values[:2] == ["4", "Margaret"]
    assert inserted.row_handle is not None
    assert _rows(path)[3]["id"] == 4

    with pytest.raises(ValueError, match="needs a value"):
        await changes.insert_row(
            InsertRowRequest(
                node_id="people.parquet",
                values=[InsertValue(column="name", value="Nobody")],
            )
        )

    landed = await changes.insert_rows(
        InsertRowsRequest(
            node_id="people.parquet",
            columns=["id", "name"],
            rows=[["5", "Edsger"], ["6", "Barbara"]],
        )
    )
    assert landed.kind == "inserted"
    assert [row["id"] for row in _rows(path)] == [1, 2, 3, 4, 5, 6]

    before = _rows(path)
    refused = await changes.insert_rows(
        InsertRowsRequest(
            node_id="people.parquet",
            columns=["id", "name"],
            rows=[["7", "Ok"], ["x", "Bad"]],
        )
    )
    assert isinstance(refused, ValuesRejected)
    assert [(cell.row, cell.column, cell.value) for cell in refused.cells] == [
        (1, "id", "x")
    ]
    assert _rows(path) == before


async def test_deletes_selected_rows(
    source: tuple[ExplorerFetch, ExplorerTableChanges, Path],
) -> None:
    fetch, changes, path = source
    page = await _page(fetch)

    result = await changes.delete_rows(
        DeleteRowsRequest(
            node_id="people.parquet",
            row_handles=[page.row_handles[0] or "", page.row_handles[2] or ""],
        )
    )

    assert result.deleted == 2
    assert [row["id"] for row in _rows(path)] == [2]


async def test_a_stale_handle_cannot_overwrite_a_newer_file(
    source: tuple[ExplorerFetch, ExplorerTableChanges, Path],
) -> None:
    fetch, changes, path = source
    page = await _page(fetch)
    newer = _people().slice(0, 1)
    pq.write_table(newer, path)

    with pytest.raises(RowConflict):
        await changes.update_cell(
            UpdateCellRequest(
                node_id="people.parquet",
                row_handle=page.row_handles[0] or "",
                column="name",
                value="Old",
            )
        )

    assert _rows(path) == newer.to_pylist()


async def test_adds_renames_and_drops_columns(
    source: tuple[ExplorerFetch, ExplorerTableChanges, Path],
) -> None:
    _fetch, changes, path = source

    await changes.add_column(
        AddColumnRequest(node_id="people.parquet", name="note", type_code="text")
    )
    assert pq.ParquetFile(path).schema_arrow.names[-1] == "note"
    assert _rows(path)[0]["note"] is None

    await changes.rename_column(
        RenameColumnRequest(node_id="people.parquet", name="note", new_name="comment")
    )
    assert pq.ParquetFile(path).schema_arrow.names[-1] == "comment"

    await changes.drop_column(DropColumnRequest(node_id="people.parquet", name="blob"))
    assert "blob" not in pq.ParquetFile(path).schema_arrow.names

    with pytest.raises(ValueError, match="already has a column"):
        await changes.add_column(
            AddColumnRequest(node_id="people.parquet", name="name", type_code="text")
        )
    with pytest.raises(ValueError, match="may not be empty can be added only"):
        await changes.add_column(
            AddColumnRequest(
                node_id="people.parquet", name="required", type_code="integer", nullable=False
            )
        )


async def test_changes_a_column_type_and_counts_rows_in_the_way(
    source: tuple[ExplorerFetch, ExplorerTableChanges, Path],
) -> None:
    _fetch, changes, path = source

    blocked = await changes.change_column_type(
        ColumnTypeRequest(node_id="people.parquet", name="name", type_code="integer")
    )
    assert isinstance(blocked, ColumnTypeBlocked)
    assert blocked.rows_not_convertible == 2  # Ada and Grace; the null converts
    assert blocked.exact is True
    assert str(pq.ParquetFile(path).schema_arrow.field("name").type) == "string"

    changed = await changes.change_column_type(
        ColumnTypeRequest(node_id="people.parquet", name="id", type_code="text")
    )
    assert changed.kind == "changed"
    assert changed.type_sql == "string"
    assert str(pq.ParquetFile(path).schema_arrow.field("id").type) == "string"
    assert [row["id"] for row in _rows(path)] == ["1", "2", "3"]


async def test_changes_whether_a_column_may_be_empty_and_counts_rows_in_the_way(
    source: tuple[ExplorerFetch, ExplorerTableChanges, Path],
) -> None:
    _fetch, changes, path = source

    blocked = await changes.change_column_nullability(
        ColumnNullabilityRequest(node_id="people.parquet", name="name", nullable=False)
    )
    assert isinstance(blocked, NullabilityBlocked)
    assert blocked.rows_without_value == 1
    assert blocked.exact is True
    assert pq.ParquetFile(path).schema_arrow.field("name").nullable is True

    changed = await changes.change_column_nullability(
        ColumnNullabilityRequest(node_id="people.parquet", name="active", nullable=False)
    )
    assert isinstance(changed, NullabilityChanged)
    assert changed.nullable is False
    assert pq.ParquetFile(path).schema_arrow.field("active").nullable is False


async def test_an_empty_file_accepts_a_first_row_and_a_required_column(
    tmp_path: Path,
) -> None:
    pq.write_table(_people().slice(0, 0), tmp_path / "empty.parquet")
    session = LocalStorage(tmp_path)
    changes = ExplorerTableChanges(session)

    await changes.add_column(
        AddColumnRequest(
            node_id="empty.parquet", name="required", type_code="integer", nullable=False
        )
    )
    inserted = await changes.insert_row(
        InsertRowRequest(
            node_id="empty.parquet",
            values=[
                InsertValue(column="id", value="1"),
                InsertValue(column="required", value="7"),
            ],
        )
    )

    assert inserted.values[0] == "1"
    assert _rows(tmp_path / "empty.parquet")[0]["required"] == 7
