"""Reading a file as rows.

The reader is chosen from the format of the file, matched exhaustively, so
adding a format without a reader fails type checking.
"""

from pathlib import Path
from typing import Any, Literal, assert_never

from anyio import to_thread

from app.adapters.explorer import archive, parquet, workbook
from app.adapters.explorer.binary import looks_binary
from app.adapters.explorer.formats import format_of
from app.adapters.explorer.handles import encode_handle
from app.adapters.explorer.members import ResolvedNode, resolve_node
from app.adapters.explorer.readers import (
    FILE_FILTER_OPERATORS,
    CsvReader,
    JsonTableReader,
    LogReader,
    Page,
    Reader,
    TextReader,
)
from app.adapters.explorer.storage import Storage
from app.adapters.fetch import FetchColumn, FetchRequest, FetchResult
from app.core.config import settings
from app.core.translation import say

CSV_READER = CsvReader()
TEXT_READER = TextReader()
JSON_TABLE_READER = JsonTableReader()
LOG_READER = LogReader()

TextualFormat = Literal["delimited", "json", "jsonl", "log", "text"]


class ExplorerFetch:
    def __init__(self, storage: Storage) -> None:
        self._storage = storage

    async def fetch(self, request: FetchRequest) -> FetchResult:
        # A file has no index to order by, and ordering one page of it would be
        # ordering the page rather than the file. Looking a value up is a scan
        # the source can do honestly, and does (D109).
        if request.sort:
            raise ValueError(say("This source cannot sort rows"))

        # One hop into the worker thread, resolution included: deciding what a
        # node id names asks the filesystem, which blocks like the read does.
        page, mode, version = await to_thread.run_sync(self._read, request)
        editable = mode != ""
        # A delimited file is held whole and rewritten to change (D51), so
        # its rows and columns can be put elsewhere in it; a Parquet file is
        # rewritten streaming but is not offered the move (D555).
        movable = mode == "delimited"
        columns = [
            column.model_copy(update=_column_capabilities(mode, column))
            for column in page.columns
        ]
        return FetchResult(
            columns=columns,
            rows=page.rows,
            has_more=page.has_more,
            # The row's own place in the file, which is not its place on the
            # page once a filter has left rows out (D109).
            row_handles=(
                [encode_handle(position, version) for position in page.positions]
                if editable and version is not None
                else [None for _ in page.rows]
            ),
            update_supported=editable,
            update_reason=None if editable else say("This file representation is read-only"),
            insert_supported=editable,
            insert_reason=None if editable else say("This file representation is read-only"),
            delete_supported=editable,
            delete_reason=None if editable else say("This file representation is read-only"),
            move_rows_supported=movable,
            move_columns_supported=movable,
        )

    def _read(self, request: FetchRequest) -> tuple[Page, str, str | None]:
        resolved = resolve_node(self._storage, request.node_id)
        if resolved.member is not None:
            with self._storage.local_file(resolved.place) as container:
                if format_of(resolved.name) == "archive":
                    # Expanded into a temporary file and read like any other,
                    # so a table inside an archive needs no second reader
                    # (D53). Paging expands it once per page, which is what
                    # the ceiling is for.
                    with archive.expanded(container, resolved.member) as entry:
                        page = self._read_path(entry, request, name=entry_name(resolved))
                        return page, "", None
                return self._sheet(resolved, container, request), "", None

        found = resolved.entry
        if found is None:
            raise ValueError(say("No such file: {node_id}", node_id=request.node_id))
        if found.is_directory:
            raise ValueError(
                say("A directory cannot be read as rows: {node_id}", node_id=request.node_id)
            )
        place = resolved.place
        before = self._storage.version(place)
        with self._storage.local_file(place) as path:
            page = self._read_path(path, request, name=place.name)
        # The mode says which representation this source can write back
        # (D48): a delimited file, held whole, is bounded by the upload
        # ceiling; a Parquet file is rewritten streaming, so its size is
        # no bound at all (D551).
        mode = ""
        if len(page.columns) > 0:
            if format_of(place.name) == "parquet":
                mode = "parquet"
            elif (
                format_of(place.name) == "delimited"
                and found.size_bytes <= settings.MAX_UPLOAD_BYTES
            ):
                mode = "delimited"
        after = self._storage.version(place)
        if mode and before != after:
            raise ValueError(say("The file changed while this page was being read; reload it"))
        return page, mode, after if mode else None

    def _read_path(self, path: Path, request: FetchRequest, *, name: str) -> Page:
        """One page out of a path, with the reader chosen by the node's name.

        The name is passed rather than taken from the path, because an entry
        expanded out of an archive lives in a temporary file whose name says
        nothing about what is in it.
        """
        match format_of(name):
            case "parquet":
                # Binary by nature, so the sniff below would refuse it. Its own
                # magic bytes are what the footer read checks instead.
                return parquet.read_page(
                    path, request.limit, request.offset, request.filters
                )
            case "workbook":
                # The first sheet somebody would see on opening it in a
                # spreadsheet: a hidden one is hidden because whoever wrote
                # the file did not mean it to be read first. Every other sheet
                # is a member of this node and is read by naming it.
                return workbook.read_page(
                    path,
                    _first_sheet(path),
                    request.limit,
                    request.offset,
                    request.filters,
                )
            case "delimited" | "json" | "jsonl" | "log" | "text" as textual:
                if looks_binary(path):
                    # Classification goes by name; the bytes get the last word.
                    raise ValueError(
                        say("This file is binary: {node_id}", node_id=request.node_id)
                    )
                return _reader_for(textual).read(
                    path, request.limit, request.offset, request.filters
                )
            case "markdown" | "document" | "image" | "audio" | "video" | "pdf" | "database" | "archive" | "opaque":
                raise ValueError(
                    say("This file cannot be read as rows: {node_id}", node_id=request.node_id)
                )
            case unreachable:
                assert_never(unreachable)

    def _sheet(
        self, resolved: ResolvedNode, path: Path, request: FetchRequest
    ) -> Page:
        """One page of one worksheet, named by the member part of the id."""
        member = resolved.member
        if member is None or not member.isdigit():
            raise ValueError(say("No such sheet: {node_id}", node_id=request.node_id))
        return workbook.read_page(
            path, int(member), request.limit, request.offset, request.filters
        )


def _column_capabilities(mode: str, column: FetchColumn) -> dict[str, Any]:
    """What the file source states every column of a page can do.

    Filtering is stated for every tabular projection, editing only where the
    representation is one the source can write back (D48). A delimited
    column is all text and may be empty; a Parquet column keeps the
    nullability its file declares and is editable only where its type
    reads back from canonical text (D551).
    """
    if mode == "parquet":
        return {
            "filter_operators": FILE_FILTER_OPERATORS,
            "editable": column.editable,
            "insertable": column.insertable,
        }
    if mode == "delimited":
        return {
            "filter_operators": FILE_FILTER_OPERATORS,
            "editable": True,
            "nullable": True,
            "insertable": True,
        }
    return {
        "filter_operators": FILE_FILTER_OPERATORS,
        "editable": False,
        "insertable": False,
    }


def _first_sheet(path: Path) -> int:
    """Which sheet a workbook opens as, and a refusal when it has none.

    Visible ones first, in the workbook's own order; a file of nothing but
    hidden sheets falls back to the first of those rather than refusing,
    because a person who opened it wants to see what is in it.
    """
    found = workbook.sheets(path)
    if not found:
        raise ValueError(say("This workbook has no sheets: {name}", name=path.name))
    visible = [sheet for sheet in found if not sheet.hidden]
    return (visible or found)[0].position


def entry_name(resolved: ResolvedNode) -> str:
    """The name of a member, which is what decides how it is read."""
    member = resolved.member or ""
    return member.rsplit("/", 1)[-1]


def _reader_for(file_format: TextualFormat) -> Reader:
    match file_format:
        case "delimited":
            return CSV_READER
        case "json" | "jsonl":
            return JSON_TABLE_READER
        case "log":
            return LOG_READER
        case "text":
            return TEXT_READER
        case unreachable:
            assert_never(unreachable)
