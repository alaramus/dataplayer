"""Rows of a Spanner table changed by their key, and references both ways (D530)."""

import uuid

import pytest

from app.adapters.fetch import FetchRequest
from app.adapters.references import (
    FollowReferenceRequest,
    NoReferencedRows,
    ReferencedRows,
    ReferenceValue,
)
from app.adapters.resources import Pooling, ResourceStore
from app.adapters.spanner.adapter import SpannerAdapter
from app.adapters.spanner.ids import table_id
from app.adapters.spanner.options import SpannerEmulator
from app.adapters.update import (
    CellEdit,
    CellsRejected,
    CellsUpdated,
    DeleteRowsRequest,
    InsertRowRequest,
    InsertRowsRequest,
    InsertValue,
    RowConflict,
    RowEdit,
    RowsInserted,
    UpdateCellRequest,
    UpdateCellsRequest,
    ValuesRejected,
)
from tests.adapters.spanner_stand import Stand, spanner_stand  # noqa: F401 - the fixture


def _adapter(stand: Stand) -> SpannerAdapter:
    return SpannerAdapter(
        SpannerEmulator(endpoint=stand.url, project=stand.project),
        pooling=Pooling(store=ResourceStore(max_entries=4, max_idle_seconds=600), connector_id=uuid.uuid4()),
    )


async def test_a_page_says_which_columns_are_edited_and_names_its_rows(spanner_stand: Stand) -> None:  # noqa: F811
    adapter = _adapter(spanner_stand)
    page = await adapter.fetch(FetchRequest(node_id=table_id(spanner_stand.instance, spanner_stand.google, "", "Singers")))
    assert page.update_supported and page.insert_supported and page.delete_supported
    by_name = {column.name: column for column in page.columns}
    assert not by_name["SingerId"].editable and by_name["SingerId"].insertable
    assert not by_name["FullName"].editable and not by_name["FullName"].insertable
    assert by_name["FirstName"].editable and by_name["Tags"].editable
    assert all(page.row_handles)
    view = await adapter.fetch(FetchRequest(node_id=table_id(spanner_stand.instance, spanner_stand.google, "", "SingerNames")))
    assert not view.update_supported and view.update_reason and not any(view.row_handles)


async def test_a_cell_is_changed_and_the_row_read_back(spanner_stand: Stand) -> None:  # noqa: F811
    adapter = _adapter(spanner_stand)
    items = table_id(spanner_stand.instance, spanner_stand.google, "shop", "Items")
    page = await adapter.fetch(FetchRequest(node_id=items))
    handle = page.row_handles[0]
    assert handle is not None
    changed = await adapter.update_cell(UpdateCellRequest(node_id=items, row_handle=handle, column="Name", value="uno"))
    assert changed.values == ["1", "uno"] and changed.row_handle != handle
    # The old handle names a row that no longer holds what it showed.
    with pytest.raises(RowConflict):
        await adapter.update_cell(UpdateCellRequest(node_id=items, row_handle=handle, column="Name", value="again"))
    await adapter.update_cell(UpdateCellRequest(node_id=items, row_handle=changed.row_handle, column="Name", value="one"))


async def test_a_block_of_cells_is_checked_whole_before_anything_is_written(spanner_stand: Stand) -> None:  # noqa: F811
    adapter = _adapter(spanner_stand)
    singers = table_id(spanner_stand.instance, spanner_stand.google, "", "Singers")
    page = await adapter.fetch(FetchRequest(node_id=singers))
    first, second = page.row_handles[0], page.row_handles[1]
    assert first is not None and second is not None
    rejected = await adapter.update_cells(
        UpdateCellsRequest(
            node_id=singers,
            rows=[
                RowEdit(row_handle=first, cells=[CellEdit(column="Rating", value="7.5")]),
                RowEdit(row_handle=second, cells=[CellEdit(column="Born", value="not a date")]),
            ],
        )
    )
    assert isinstance(rejected, CellsRejected) and [(one.row, one.column) for one in rejected.cells] == [(1, "Born")]
    updated = await adapter.update_cells(
        UpdateCellsRequest(
            node_id=singers,
            rows=[
                RowEdit(
                    row_handle=first,
                    cells=[
                        CellEdit(column="Tags", value='["a", "b"]'),
                        CellEdit(column="Photo", value="0xFF00"),
                        CellEdit(column="Updated", value="spanner.commit_timestamp()"),
                    ],
                ),
                RowEdit(row_handle=second, cells=[CellEdit(column="Info", value='{"k": 1}')]),
            ],
        )
    )
    assert isinstance(updated, CellsUpdated)
    assert updated.rows[0].values[11] == '["a","b"]' and updated.rows[0].values[8] == "0xFF00"
    assert updated.rows[0].values[10] is not None and updated.rows[0].values[10].endswith("Z")
    assert updated.rows[1].values[7] == '{"k":1}'
    with pytest.raises(ValueError, match="cannot be edited"):
        await adapter.update_cells(
            UpdateCellsRequest(node_id=singers, rows=[RowEdit(row_handle=updated.rows[1].row_handle, cells=[CellEdit(column="FullName", value="x")])])
        )


async def test_rows_are_inserted_with_defaults_and_refused_whole(spanner_stand: Stand) -> None:  # noqa: F811
    adapter = _adapter(spanner_stand)
    concerts = table_id(spanner_stand.instance, spanner_stand.google, "", "Concerts")
    one = await adapter.insert_row(InsertRowRequest(node_id=concerts, values=[InsertValue(column="Venue", value="Arena")]))
    # The key came from its default, GENERATE_UUID(), and back to the grid.
    assert one.values[0] is not None and len(one.values[0]) == 36 and one.values[2] == "Arena"
    assert one.row_handle is not None
    items = table_id(spanner_stand.instance, spanner_stand.google, "shop", "Items")
    rejected = await adapter.insert_rows(
        InsertRowsRequest(node_id=items, columns=["Id", "Name"], rows=[["10", "ten"], ["eleven", "x"]])
    )
    assert isinstance(rejected, ValuesRejected) and rejected.cells[0].row == 1
    inserted = await adapter.insert_rows(
        InsertRowsRequest(node_id=items, columns=["Id", "Name"], rows=[["10", "ten"], ["11", None]])
    )
    assert isinstance(inserted, RowsInserted) and inserted.inserted == 2
    page = await adapter.fetch(FetchRequest(node_id=items))
    handles = [handle for row, handle in zip(page.rows, page.row_handles, strict=True) if row[0] in ("10", "11")]
    assert (await adapter.delete_rows(DeleteRowsRequest(node_id=items, row_handles=[h for h in handles if h]))).deleted == 2
    with pytest.raises(ValueError, match="Invalid value"):
        await adapter.insert_row(InsertRowRequest(node_id=concerts, values=[InsertValue(column="SingerId", value="x")]))


async def test_deleting_a_parent_takes_its_interleaved_children(spanner_stand: Stand) -> None:  # noqa: F811
    adapter = _adapter(spanner_stand)
    singers = table_id(spanner_stand.instance, spanner_stand.google, "", "Singers")
    albums = table_id(spanner_stand.instance, spanner_stand.google, "", "Albums")
    await adapter.insert_rows(InsertRowsRequest(node_id=singers, columns=["SingerId", "LastName"], rows=[["50", "Gone"]]))
    await adapter.insert_rows(InsertRowsRequest(node_id=albums, columns=["SingerId", "AlbumId", "Title"], rows=[["50", "1", "x"]]))
    page = await adapter.fetch(FetchRequest(node_id=singers))
    handle = next(handle for row, handle in zip(page.rows, page.row_handles, strict=True) if row[0] == "50")
    assert handle is not None
    await adapter.delete_rows(DeleteRowsRequest(node_id=singers, row_handles=[handle]))
    left = await adapter.fetch(FetchRequest(node_id=albums))
    assert all(row[0] != "50" for row in left.rows)


async def test_references_lead_to_the_parent_the_key_and_back(spanner_stand: Stand) -> None:  # noqa: F811
    adapter = _adapter(spanner_stand)
    concerts = table_id(spanner_stand.instance, spanner_stand.google, "", "Concerts")
    singers = table_id(spanner_stand.instance, spanner_stand.google, "", "Singers")
    albums = table_id(spanner_stand.instance, spanner_stand.google, "", "Albums")
    page = await adapter.fetch(FetchRequest(node_id=albums))
    assert [(one.name, one.columns) for one in page.references] == [("INTERLEAVE IN PARENT", ["SingerId"])]
    parent = await adapter.follow_reference(
        FollowReferenceRequest(node_id=albums, reference="INTERLEAVE IN PARENT", values=[ReferenceValue(column="SingerId", value="1")])
    )
    assert isinstance(parent, ReferencedRows) and parent.node.id == singers
    key = await adapter.follow_reference(
        FollowReferenceRequest(node_id=concerts, reference="FK_ConcertSinger", values=[ReferenceValue(column="SingerId", value="1")])
    )
    assert isinstance(key, ReferencedRows) and key.filters[0].column == "SingerId"
    empty = await adapter.follow_reference(
        FollowReferenceRequest(node_id=concerts, reference="FK_ConcertSinger", values=[ReferenceValue(column="SingerId", value=None)])
    )
    assert isinstance(empty, NoReferencedRows)
    arriving = await adapter.arriving_references(singers)
    names = [one.name for one in arriving]
    assert f"INTERLEAVE IN PARENT@{albums}" in names and f"FK_ConcertSinger@{concerts}" in names
    back = await adapter.follow_reference(
        FollowReferenceRequest(
            node_id=singers,
            reference=f"FK_ConcertSinger@{concerts}",
            direction="incoming",
            values=[ReferenceValue(column="SingerId", value="1")],
        )
    )
    assert isinstance(back, ReferencedRows) and back.node.id == concerts


async def test_a_postgresql_table_is_edited_the_same_way(spanner_stand: Stand) -> None:  # noqa: F811
    adapter = _adapter(spanner_stand)
    singers = table_id(spanner_stand.instance, spanner_stand.postgres, "public", "singers")
    inserted = await adapter.insert_row(
        InsertRowRequest(
            node_id=singers,
            values=[InsertValue(column="singer_id", value="70"), InsertValue(column="price", value="1.25"), InsertValue(column="info", value='{"a": 2}')],
        )
    )
    assert inserted.values[0] == "70" and inserted.values[2] == "none" and inserted.values[6] == "1.25"
    assert inserted.row_handle is not None
    changed = await adapter.update_cell(
        UpdateCellRequest(node_id=singers, row_handle=inserted.row_handle, column="first_name", value="Pg")
    )
    assert changed.values[1] == "Pg" and changed.values[12] == "Pg none"
    assert (await adapter.delete_rows(DeleteRowsRequest(node_id=singers, row_handles=[changed.row_handle]))).deleted == 1
