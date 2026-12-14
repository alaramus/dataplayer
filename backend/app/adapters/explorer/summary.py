"""Describing one node of a file source: its facts, and what its format states.

Nothing here is a viewer and nothing here is an action (D75). Every reader is
one this source already had — the archive's central directory, the workbook's
sheet list, the Parquet footer, the media header — and the only reading written
for this capability is the one pass that counts the lines of a text file, which
nothing else needed.

Two ceilings hold it up: a file larger than `MAX_COUNTED_BYTES` is not counted
and says so, and a directory of more than `MAX_ENTRIES` is not counted for the
reason its listing is refused.

A file is read through the storage's own `open`, except the three formats whose
libraries open a path — a workbook, an archive, Parquet — which are read from
a local copy (D152). A summary of a recording on a remote storage costs its
header, not the recording.
"""

import codecs
import csv
import io
import re
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import BinaryIO

from anyio import to_thread
lazy from PIL import Image, UnidentifiedImageError

from app.adapters.dataset import WorksheetDataset
from app.adapters.delimited import delimiter_name, delimiter_of, usable_names
from app.adapters.explorer import archive, media, parquet, workbook
from app.adapters.explorer.catalog import MAX_ENTRIES
from app.adapters.explorer.content import IMAGE_MEDIA_TYPES
from app.adapters.explorer.formats import (
    TABLE,
    format_of,
    representations_inside_archive,
    representations_of,
    worded,
)
from app.adapters.explorer.members import ResolvedNode, resolve_node
from app.adapters.explorer.storage import Entry, Storage, is_bucket
from app.adapters.protocol import NodeNotFound
from app.adapters.summary import (
    ArchiveContents,
    AudioContents,
    DelimitedContents,
    DirectoryContents,
    EntryContents,
    ImageContents,
    LineEndings,
    NodeContents,
    NodeSummary,
    PdfContents,
    TextContents,
    TextEncoding,
    VideoContents,
    WorkbookContents,
)
from app.core.translation import N_, say

# What is read to count lines or rows. Well above the 4 MB a document is edited
# whole at (D48) and far below what a log directory holds: the point is that a
# file nobody would wait for is not waited for.
MAX_COUNTED_BYTES = 32 * 1024 * 1024

COUNT_CHUNK_BYTES = 256 * 1024

# Both spellings and the lone carriage return, longest first so a `\r\n` is one
# terminator rather than two.
_TERMINATOR = re.compile(rb"\r\n|\n|\r")

_TOO_LARGE = N_("This file is larger than {megabytes} MB and was not read through")


class ExplorerSummaries:
    """The `node-summary` capability of a tree of files."""

    def __init__(self, storage: Storage) -> None:
        self._storage = storage

    async def node_summary(self, node_id: str) -> NodeSummary:
        return await to_thread.run_sync(self._describe, node_id)

    def _describe(self, node_id: str) -> NodeSummary:
        # Resolution judges containment before anything is opened, exactly as
        # every other read of this source does (D8).
        resolved = resolve_node(self._storage, node_id)
        if resolved.member is not None:
            with self._storage.local_file(resolved.place) as path:
                return _member(resolved, path, node_id)
        entry = resolved.entry
        if entry is None:
            raise NodeNotFound(node_id)
        if entry.is_directory:
            return _directory(self._storage, entry, node_id)
        return _file(self._storage, entry, node_id)


def _file(storage: Storage, entry: Entry, node_id: str) -> NodeSummary:
    contents, notice = _contents(storage, entry)
    return NodeSummary(
        node_id=node_id,
        name=entry.name,
        kind="file",
        representations=worded(representations_of(entry.name)),
        size_bytes=entry.size_bytes,
        modified_at=entry.modified_at,
        accessed_at=entry.accessed_at,
        created_at=entry.created_at,
        permissions=entry.permissions,
        storage_class=entry.storage_class,
        contents=contents,
        notice=notice,
    )


def _directory(storage: Storage, entry: Entry, node_id: str) -> NodeSummary:
    return NodeSummary(
        node_id=node_id,
        name=entry.name,
        kind="bucket" if is_bucket(storage, entry.place) else "directory",
        # A folder is walked into rather than opened, so it declares none — the
        # same answer its catalog node gives.
        representations=[],
        size_bytes=entry.size_bytes,
        modified_at=entry.modified_at,
        accessed_at=entry.accessed_at,
        created_at=entry.created_at,
        permissions=entry.permissions,
        storage_class=entry.storage_class,
        contents=_directory_contents(storage, entry),
    )


def _member(resolved: ResolvedNode, path: Path, node_id: str) -> NodeSummary:
    """A node that lives inside a container file: a sheet, or an archive entry."""
    if format_of(resolved.name) == "archive":
        return _entry(resolved, path, node_id)
    return _worksheet(resolved, path, node_id)


def _entry(resolved: ResolvedNode, path: Path, node_id: str) -> NodeSummary:
    member = resolved.member
    if member is None:
        raise NodeNotFound(node_id)
    try:
        entry = archive.entry_at(path, member)
    except ValueError:
        raise NodeNotFound(node_id) from None
    return NodeSummary(
        node_id=node_id,
        name=entry.name,
        kind="entry",
        representations=(
            worded(representations_inside_archive(entry.name))
            if entry.readable
            else []
        ),
        size_bytes=None if entry.is_directory else entry.size_bytes,
        modified_at=entry.modified_at,
        contents=EntryContents(
            compressed_bytes=None if entry.is_directory else entry.compressed_bytes,
            encrypted=entry.is_encrypted,
            link=entry.is_link,
        ),
        # An entry is not expanded to be described: what it holds costs a write
        # of up to 32 MB (D53), and this question is not worth one.
        notice=None,
    )


def _worksheet(resolved: ResolvedNode, path: Path, node_id: str) -> NodeSummary:
    member = resolved.member
    if member is None or not member.isdigit():
        raise NodeNotFound(node_id)
    try:
        sheets = workbook.sheets(path)
    except ValueError as exc:
        raise NodeNotFound(node_id) from exc
    facts = next(
        (sheet for sheet in sheets if sheet.position == int(member)), None
    )
    if facts is None:
        raise NodeNotFound(node_id)
    return NodeSummary(
        node_id=node_id,
        name=facts.title,
        kind="dataset",
        representations=worded([TABLE]),
        # A sheet has no bytes and no times of its own; the workbook has both,
        # and answering with the workbook's would be answering about the wrong
        # node.
        contents=WorksheetDataset(
            workbook=resolved.name,
            sheet_name=facts.title,
            sheet_position=facts.position,
            sheet_count=len(sheets),
            hidden=facts.hidden,
            rows=facts.rows,
            columns=facts.columns,
        ),
    )


def _contents(storage: Storage, entry: Entry) -> tuple[NodeContents | None, str | None]:
    """What the format states, or why it could not say.

    Every message here is written in this repository. A reader's own refusal is
    passed on, an `OSError` is not: its text carries the path of the file, and
    driver text never reaches a caller (ENGINEERING).
    """
    try:
        return _read_contents(storage, entry), None
    except ValueError as exc:
        return None, str(exc)
    except OSError:
        return None, say("This file could not be read")


def _read_contents(storage: Storage, entry: Entry) -> NodeContents | None:
    name = entry.name
    opened = partial(storage.open, entry.place)
    match format_of(name):
        case "delimited":
            return _delimited_contents(name, entry.size_bytes, opened)
        case "text" | "markdown" | "json" | "jsonl" | "log":
            # A log is text as far as this is concerned: how many lines, what
            # encoding, how long the longest one is. What shape those lines are
            # in is a question the table asks, not the summary.
            return _text_contents(entry.size_bytes, opened)
        case "parquet" | "workbook" | "archive":
            with storage.local_file(entry.place) as path:
                return _copied_contents(path)
        case "image":
            with opened() as handle:
                return _image_contents(handle)
        case "audio":
            with opened() as handle:
                facts = media.audio_facts(name, handle)
            return AudioContents(
                media_type=facts.media_type,
                duration_seconds=facts.duration_seconds,
                channels=facts.channels,
                sample_rate=facts.sample_rate,
            )
        case "video":
            with opened() as handle:
                video = media.video_facts(name, handle)
            return VideoContents(
                media_type=video.media_type,
                duration_seconds=video.duration_seconds,
                width=video.width,
                height=video.height,
            )
        case "pdf":
            with opened() as handle:
                return PdfContents(version=media.pdf_facts(name, handle).version)
        case "database" | "document" | "opaque":
            # A database says what it holds through its viewer (D262). A font, an executable, a legacy document: the facts every file
            # has are the whole answer, and inventing more would need a
            # decoder this source does not have.
            return None


@dataclass(frozen=True)
class _TextScan:
    """One pass over the bytes of a file, and everything it can state."""

    encoding: TextEncoding
    lines: int | None = None
    longest_line_bytes: int | None = None
    line_endings: LineEndings | None = None
    not_counted: str | None = None


def _copied_contents(path: Path) -> NodeContents | None:
    """A format whose library opens a path, read from the file that holds it."""
    match format_of(path.name):
        case "parquet":
            return parquet.describe(path)[1]
        case "workbook":
            return _workbook_contents(path)
        case _:
            return _archive_contents(path)


def _text_contents(size_bytes: int, opened: Callable[[], BinaryIO]) -> TextContents:
    scan = _scan(size_bytes, opened)
    return TextContents(
        encoding=scan.encoding,
        lines=scan.lines,
        longest_line_bytes=scan.longest_line_bytes,
        line_endings=scan.line_endings,
        not_counted=scan.not_counted,
    )


def _delimited_contents(
    name: str, size_bytes: int, opened: Callable[[], BinaryIO]
) -> DelimitedContents:
    scan = _scan(size_bytes, opened)
    if scan.not_counted is not None:
        return DelimitedContents(
            encoding=scan.encoding, not_counted=scan.not_counted
        )
    try:
        delimiter, columns, rows = _count_rows(name, opened)
    except csv.Error:
        # A field longer than the parser's limit, or a line it cannot read.
        # The file is still a file, and its own facts still stand.
        return DelimitedContents(
            encoding=scan.encoding,
            not_counted=say("This file could not be read as delimited rows"),
        )
    return DelimitedContents(
        delimiter=delimiter_name(delimiter),
        columns=columns,
        rows=rows,
        encoding=scan.encoding,
    )


def _count_rows(name: str, opened: Callable[[], BinaryIO]) -> tuple[str, int, int]:
    """The delimiter, the width of the header and the number of data rows.

    Counted by `csv` rather than by newlines: a quoted value may hold a line
    ending, and a count that ignored that would disagree with the grid.
    """
    with io.TextIOWrapper(
        opened(), encoding="utf-8", errors="replace", newline=""
    ) as handle:
        delimiter = delimiter_of(name, handle.readline())
        handle.seek(0)
        reader = csv.reader(handle, delimiter=delimiter)
        header = next(reader, None)
        if header is None:
            return delimiter, 0, 0
        return delimiter, len(usable_names(header)), sum(1 for _ in reader)


def _workbook_contents(path: Path) -> WorkbookContents:
    sheets = workbook.sheets(path)
    return WorkbookContents(
        sheets=len(sheets),
        hidden_sheets=sum(1 for sheet in sheets if sheet.hidden),
    )


def _archive_contents(path: Path) -> ArchiveContents:
    totals = archive.totals(path)
    return ArchiveContents(
        entries=totals.entries,
        files=totals.files,
        directories=totals.directories,
        size_bytes=totals.size_bytes,
        compressed_bytes=totals.compressed_bytes,
        encrypted=totals.encrypted,
        links=totals.links,
    )


def _image_contents(handle: BinaryIO) -> ImageContents:
    """The header of an image, without decoding a pixel.

    Pillow reads the header on `open` and the raster only when it is asked for
    one, so this costs a few kilobytes whatever the image weighs. Its own
    messages name the file, so the refusal is ours.
    """
    try:
        with Image.open(handle) as image:
            media_type = IMAGE_MEDIA_TYPES.get(image.format or "")
            width, height = image.size
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError):
        raise ValueError(say("This file is not a valid PNG or JPEG image")) from None
    if media_type is None:
        raise ValueError(say("Only PNG and JPEG images are described here"))
    if width < 1 or height < 1:
        raise ValueError(say("This image states no size"))
    return ImageContents(media_type=media_type, width=width, height=height)


def _directory_contents(storage: Storage, folder: Entry) -> DirectoryContents:
    """One level of a folder, counted with one listing.

    Bounded by the number its own listing is bounded by, so a folder the
    catalog refuses to list is a folder this refuses to count, with the same
    number in both messages. What the listing leaves out — a link out of the
    root, one whose target has gone — is not counted either, so the count is
    of the rows the catalog shows.
    """
    try:
        entries = storage.entries(folder.place)
    except OSError:
        return DirectoryContents(not_counted=say("This folder could not be read"))
    if len(entries) > MAX_ENTRIES:
        return DirectoryContents(
            not_counted=say("This folder holds more than {count} entries", count=MAX_ENTRIES)
        )
    directories = sum(1 for entry in entries if entry.is_directory)
    return DirectoryContents(
        entries=len(entries), files=len(entries) - directories, directories=directories
    )


def _scan(size_bytes: int, opened: Callable[[], BinaryIO]) -> _TextScan:
    """One pass over the bytes: the encoding, the lines and the longest of them.

    Chunked and bounded, so nothing here holds a file — or a line — whole. The
    terminator is looked for in both spellings and in the lone carriage return,
    because "which of them is in this file" is one of the things being asked.
    """
    if size_bytes > MAX_COUNTED_BYTES:
        return _TextScan(
            encoding=_encoding_of_prefix(opened),
            not_counted=say(_TOO_LARGE, megabytes=MAX_COUNTED_BYTES // (1024 * 1024)),
        )

    decoder = codecs.getincrementaldecoder("utf-8")()
    valid = True
    bom = False
    first = True
    lf = 0
    crlf = 0
    carriage = 0
    longest = 0
    current = 0
    carry = b""

    with opened() as handle:
        while chunk := handle.read(COUNT_CHUNK_BYTES):
            if first:
                bom = chunk.startswith(codecs.BOM_UTF8)
                first = False
            if valid:
                try:
                    decoder.decode(chunk)
                except UnicodeDecodeError:
                    valid = False

            data = carry + chunk
            carry = b""
            if data.endswith(b"\r"):
                # Held back: the next chunk may open with the other half of a
                # `\r\n`, and a terminator split across a read is still one.
                data = data[:-1]
                carry = b"\r"

            position = 0
            for match in _TERMINATOR.finditer(data):
                current += match.start() - position
                longest = max(longest, current)
                current = 0
                position = match.end()
                if match.group() == b"\r\n":
                    crlf += 1
                elif match.group() == b"\n":
                    lf += 1
                else:
                    carriage += 1
            current += len(data) - position

    if carry:
        # The file ends with a carriage return, which terminates its last line.
        longest = max(longest, current)
        current = 0
        carriage += 1
    longest = max(longest, current)

    if valid:
        try:
            decoder.decode(b"", final=True)
        except UnicodeDecodeError:
            # Truncated in the middle of a character: the bytes are not text.
            valid = False

    terminators = lf + crlf + carriage
    return _TextScan(
        encoding=_encoding(valid, bom),
        lines=terminators + (1 if current > 0 else 0),
        longest_line_bytes=longest,
        line_endings=_endings(lf, crlf, carriage),
        not_counted=None,
    )


def _encoding(valid: bool, bom: bool) -> TextEncoding:
    if not valid:
        return "not-utf-8"
    return "utf-8-bom" if bom else "utf-8"


def _encoding_of_prefix(opened: Callable[[], BinaryIO]) -> TextEncoding:
    """The encoding of a file too large to read through.

    One chunk decides it: a byte that is not UTF-8 in the first quarter of a
    megabyte is enough to say the file is not, while the absence of one says
    only that the beginning is — which is why the count beside it is absent and
    the reason is stated.
    """
    with opened() as handle:
        head = handle.read(COUNT_CHUNK_BYTES)
    decoder = codecs.getincrementaldecoder("utf-8")()
    try:
        decoder.decode(head)
    except UnicodeDecodeError:
        return "not-utf-8"
    return "utf-8-bom" if head.startswith(codecs.BOM_UTF8) else "utf-8"


def _endings(lf: int, crlf: int, carriage: int) -> LineEndings:
    present = [
        name
        for name, count in (("lf", lf), ("crlf", crlf), ("cr", carriage))
        if count > 0
    ]
    if not present:
        return "none"
    if len(present) > 1:
        return "mixed"
    single = present[0]
    # Narrowed by hand: a list comprehension cannot carry the literal type.
    if single == "lf":
        return "lf"
    return "crlf" if single == "crlf" else "cr"

