"""Tables pasted into a folder become CSV or Parquet files, one each (D165, D168, D171, D547).

A table is anything its source describes and exports whole: a PostgreSQL
relation, a Redis key, folder or database. One is saved under the name
its window asks for; several go straight to Save, each named after itself.
"""

import asyncio
from contextlib import ExitStack
from functools import partial

from anyio import to_thread

from app.adapters.actions import ActionRefused
from app.adapters.explorer.storage import Place, Storage, is_plain_name, node_id_of
from app.adapters.export import ExportRequest
from app.adapters.protocol import (
    AdapterError,
    DataAdapter,
    NodeNotFound,
    SupportsExport,
    SupportsFetch,
    SupportsRelationModel,
)
from app.adapters.relation import RelationModel
from app.adapters.table_files import TableFileFormat
from app.connectors import downloads, imports
from app.connectors.paste.files import (
    MAX_TRANSFER_BYTES,
    TransfersFiles,
    destination_folder,
    free_place,
    place_for,
    storage_of,
)
from app.connectors.paste.kinds import offered, refused, text_column
from app.connectors.paste.models import (
    Availability,
    ClipboardMode,
    Conflict,
    Foreseen,
    PairEnd,
    PasteColumn,
    PasteKindName,
    PasteOffer,
    PastePair,
    PasteRun,
    PasteWorkflow,
)
from app.connectors.paste.transfer import (
    Transfer,
    TransferItem,
    TransferPlan,
    TransferReport,
    TransferStopped,
)
from app.core.access import Access
from app.core.translation import N_, say

NOT_A_RELATION = N_("Copy a table or a view")
GONE = N_("The copied table no longer exists")
# Each one is described at every change of a tick; a hundred bounds that.
MAX_TABLES = 100
TOO_LARGE: dict[TableFileFormat, str] = {
    "csv": N_("The tables exceed 10 GB as CSV"),
    "parquet": N_("The tables exceed 10 GB as Parquet"),
}


def suggested_name(relation: str, file_format: TableFileFormat = "csv") -> str:
    return f"{downloads.safe_stem(relation)}{downloads.EXTENSIONS[file_format]}"


def csv_name(typed: str, file_format: TableFileFormat = "csv") -> str:
    """The name typed, ending in the format's extension.

    Not D45's rule, which keeps any delimited extension: a `.tsv` holding
    commas would be read back as one column.
    """
    name = typed.strip()
    if not is_plain_name(name):
        raise ActionRefused(
            "not_applicable", say("A name must be a single plain name, without separators")
        )
    extension = downloads.EXTENSIONS[file_format]
    return name if name.lower().endswith(extension) else f"{name}{extension}"


class RelationCsv:
    name: PasteKindName = "relation_csv"
    title = N_("Save as CSV")
    needs = N_("Tick a table or a view")
    doing = N_("Saving as CSV")
    done = N_("saved")
    mode: ClipboardMode = "copy"
    workflow: PasteWorkflow = "file-name"
    converts = True
    # Allowed, unlike a move's (D163): the source is not a file, so the file
    # replaced cannot be the source itself.
    can_replace = True
    source_requires: Access = "read"
    destination_requires: Access = "write"
    changes_source = False
    makes = True
    pipelines = True
    outranks: tuple[PasteKindName, ...] = ()
    file_format: TableFileFormat = "csv"

    def suggested(self, relation: str) -> str:
        return suggested_name(relation, self.file_format)

    def named(self, typed: str) -> str:
        return csv_name(typed, self.file_format)

    def takes_from(self, source: DataAdapter) -> bool:
        return isinstance(source, SupportsExport) and isinstance(
            source, SupportsRelationModel
        )

    def serves(self, source: DataAdapter, destination: DataAdapter) -> bool:
        return self.takes_from(source) and isinstance(destination, TransfersFiles)

    async def supply(self, source: DataAdapter, node_ids: list[str]) -> Availability:
        # The selection is on screen, so a node the source cannot describe is
        # one that is not a relation rather than one that went away.
        found = await _relations(source, node_ids, gone=NOT_A_RELATION)
        if isinstance(found, str):
            return Availability(available=False, reason=found)
        return Availability(available=True)

    async def offer(
        self, source: DataAdapter, destination: DataAdapter, pair: PastePair
    ) -> PasteOffer:
        found = await _relations(source, pair.source_node_ids, gone=GONE)
        if isinstance(found, str):
            return refused(self, found)
        names = [self.suggested(model.name) for model in found]
        taken = await _taken_in(destination, pair.destination_node_id, names)
        if isinstance(taken, str):
            return refused(self, taken)
        if len(found) == 1:
            return offered(
                self, available=True, name_conflict=bool(taken), suggested_name=names[0]
            )
        # Several are named after themselves, so no window asks for a name; a
        # taken one asks once, for all of them (D171).
        return offered(
            self,
            available=not taken,
            reason=_already_there(taken),
            name_conflict=bool(taken),
            workflow="run",
        )

    def made(
        self, source: Foreseen, name: str | None, columns: list[PasteColumn] | None
    ) -> Foreseen | None:
        del columns  # every column goes, as the window saves them
        if source.kind != "table":
            return None
        try:
            file = self.named(name) if name else self.suggested(source.name)
        except ActionRefused:
            file = self.suggested(source.name)
        # Read back, a CSV names what it holds and types none of it.
        return Foreseen(
            kind="file", name=file, columns=[text_column(column.name) for column in source.columns]
        )

    async def foresee(
        self,
        source: DataAdapter,
        destination: DataAdapter,
        source_end: PairEnd,
        target_end: PairEnd,
    ) -> PasteOffer:
        if isinstance(source_end, Foreseen):
            if source_end.kind != "table":
                return refused(self, say(NOT_A_RELATION))
            relation = source_end.name
        elif source_end is None or not isinstance(source, SupportsRelationModel):
            return refused(self, say(NOT_A_RELATION))
        else:
            found = await _relation(source, source_end, gone=GONE)
            if isinstance(found, str):
                return refused(self, found)
            relation = found.name
        suggested = self.suggested(relation)
        if isinstance(target_end, Foreseen):
            if target_end.kind != "folder":
                return refused(self, say("Choose a destination folder"))
            # A folder a link has yet to make holds no name to be taken.
            return offered(self, available=True, suggested_name=suggested)
        taken = await _taken_in(destination, target_end, [suggested])
        if isinstance(taken, str):
            return refused(self, taken)
        return offered(self, available=True, name_conflict=bool(taken), suggested_name=suggested)

    async def plan(
        self, source: DataAdapter, destination: DataAdapter, request: PasteRun
    ) -> TransferPlan:
        found = await _relations(source, request.source_node_ids, gone=GONE)
        if isinstance(found, str):
            raise ActionRefused("not_applicable", found)
        empty = next((model for model in found if not model.columns), None)
        if empty is not None:
            raise ActionRefused("not_applicable", say("{name} has no columns", name=empty.name))
        one = len(found) == 1
        names = (
            [self.named(request.name or self.suggested(found[0].name))]
            if one
            else [self.suggested(model.name) for model in found]
        )
        storage = storage_of(destination)
        try:
            folder = await to_thread.run_sync(
                _checked, storage, request.destination_node_id, names, request.conflict
            )
        except (OSError, ValueError):
            raise ActionRefused(
                "not_applicable", say("The destination is unavailable")
            ) from None
        return TransferPlan(
            items=[
                TransferItem(node_id=node_id, name=model.name[:255])
                for node_id, model in zip(request.source_node_ids, found, strict=True)
            ],
            bytes_total=None,
            place=folder.name,
            name=names[0] if one else None,
        )

    async def transfer(
        self,
        source: DataAdapter,
        destination: DataAdapter,
        transfer: Transfer,
        report: TransferReport,
    ) -> None:
        """One file after another; one failing does not stop the next."""
        storage = storage_of(destination)
        written: set[str] = set()
        for item in transfer.items:
            item.outcome = "running"
            transfer.current = item.name
            await report.progressed()
            try:
                await _saved(self, source, storage, transfer, item, report, written)
            except asyncio.CancelledError:
                item.outcome = "stopped"
                item.message = say(
                    "{name} was stopped while it was being written; no file was left",
                    name=_file_of(self, transfer, item),
                )
                raise
            except TransferStopped as stop:
                item.outcome, item.failed = "failed", 1
                item.message = _about(self, transfer, item, stop.message)
                raise
            except ActionRefused as refusal:
                item.outcome = "failed"
                item.message = _about(self, transfer, item, refusal.message)
            except AdapterError as failure:
                item.outcome = "failed"
                item.message = _about(self, transfer, item, failure.message)
            except FileExistsError:
                item.outcome = "failed"
                item.message = say("{name} is already there", name=_file_of(self, transfer, item))
            except (OSError, ValueError):
                item.outcome = "failed"
                item.message = _about(self, transfer, item, say("The file could not be written"))
            if item.outcome == "failed":
                item.failed = 1
            await report.progressed()
        transfer.current = None

    def told(self, transfer: Transfer, stopped: str | None = None) -> str:
        items = transfer.items
        place = transfer.place_label
        if len(items) == 1:
            item = items[0]
            if item.outcome == "done":
                said = {"name": item.published_as, "place": place, "count": item.rows or 0}
                if said["count"] == 1:
                    return say("{name} saved in {place} with {count} row", **said)
                return say("{name} saved in {place} with {count} rows", **said)
            if item.outcome == "stopped":
                return say("{name} was not saved: it was stopped", name=transfer.name)
            if item.message is not None:
                return item.message
            if stopped is None:
                return say("{name} was not saved: it failed", name=transfer.name)
            return say("{name} was not saved: {reason}", name=transfer.name, reason=stopped)
        saved = sum(1 for item in items if item.outcome == "done")
        # Several were asked for, so the count of them is never one.
        if saved == len(items):
            return say("{count} files saved in {place}", count=saved, place=place)
        failed = sum(1 for item in items if item.outcome == "failed")
        halted = any(item.outcome == "stopped" for item in items)
        missing = sum(1 for item in items if item.outcome in ("pending", "running"))
        parts = [
            *([say("{count} failed", count=failed)] if failed else []),
            *([say("stopped")] if halted else []),
            *([say("{count} not attempted", count=missing)] if missing else []),
        ]
        sentence = say(
            "{done} of {count} files saved in {place}", done=saved, count=len(items), place=place
        )
        if parts:
            sentence += f"; {', '.join(parts)}"
        return sentence if stopped is None else f"{sentence}. {stopped}"


async def _relations(
    source: DataAdapter, node_ids: list[str], *, gone: str
) -> list[RelationModel] | str:
    """Each relation on the clipboard, or why they cannot all be saved."""
    if not isinstance(source, SupportsRelationModel):
        return say(NOT_A_RELATION)
    if len(node_ids) > MAX_TABLES:
        return say("Save at most {count} tables at a time", count=MAX_TABLES)
    if len(set(node_ids)) != len(node_ids):
        return say("The selection contains a table twice")
    found: list[RelationModel] = []
    for node_id in node_ids:
        one = await _relation(source, node_id, gone=gone)
        if isinstance(one, str):
            return one
        found.append(one)
    return found


async def _relation(
    source: SupportsRelationModel, node_id: str, *, gone: str
) -> RelationModel | str:
    try:
        return await source.relation_model(node_id)
    except NodeNotFound:
        return say(gone)
    except ValueError:
        return say(NOT_A_RELATION)
    except AdapterError:
        return say("The copied connection is unavailable")


async def _taken_in(
    destination: DataAdapter, folder_id: str | None, names: list[str]
) -> list[str] | str:
    """Which of these names the folder holds already, or why it cannot say."""
    try:
        return await to_thread.run_sync(_taken, storage_of(destination), folder_id, names)
    except ActionRefused as refusal:
        return refusal.message
    except (OSError, ValueError):
        return say("The destination is unavailable")


def _taken(storage: Storage, folder_id: str | None, names: list[str]) -> list[str]:
    folder = destination_folder(storage, folder_id)
    return sorted(
        name for name in set(names) if storage.entry(storage.child(folder, name)) is not None
    )


def _already_there(taken: list[str]) -> str | None:
    if not taken:
        return None
    if len(taken) == 1:
        return say("{name} is already there", name=taken[0])
    others = len(taken) - 1
    if others == 1:
        return say("{name} and {count} other file are already there", name=taken[0], count=1)
    return say("{name} and {count} other files are already there", name=taken[0], count=others)


def _checked(
    storage: Storage, folder_id: str | None, names: list[str], conflict: Conflict
) -> Place:
    """The destination folder, once every name has a place under the conflict rule."""
    folder = destination_folder(storage, folder_id)
    for name in dict.fromkeys(names):
        place_for(storage, folder, name, conflict)
    return folder


def _target(
    storage: Storage,
    folder_id: str | None,
    name: str,
    conflict: Conflict,
    written: set[str],
) -> Place:
    """Where one file goes; a name this transfer already wrote keeps both."""
    folder = destination_folder(storage, folder_id)
    if name in written:
        return free_place(storage, folder, name)
    return place_for(storage, folder, name, conflict)


def _file_of(kind: RelationCsv, transfer: Transfer, item: TransferItem) -> str:
    """The file an item is saved as, before it is known what it was published as."""
    if len(transfer.items) == 1 and transfer.name:
        return transfer.name
    return kind.suggested(item.name)


def _about(kind: RelationCsv, transfer: Transfer, item: TransferItem, reason: str) -> str:
    """Why one file was not saved, in a sentence that names it."""
    return say(
        "{name} was not saved: {reason}",
        name=_file_of(kind, transfer, item),
        reason=f"{reason[:1].lower()}{reason[1:]}",
    )


async def _saved(
    kind: RelationCsv,
    source: DataAdapter,
    storage: Storage,
    transfer: Transfer,
    item: TransferItem,
    report: TransferReport,
    written: set[str],
) -> None:
    """Stream the rows into the file where it is going; publish it only whole."""
    if not isinstance(source, SupportsExport) or not isinstance(
        source, SupportsRelationModel
    ):
        raise ActionRefused("not_applicable", say("This connection cannot export rows"))
    found = await _relation(source, item.node_id, gone=GONE)
    if isinstance(found, str):
        raise ActionRefused("not_applicable", found)
    columns = [column.name for column in found.columns]
    if not columns:
        raise ActionRefused("not_applicable", say("The table has no columns"))
    name = _file_of(kind, transfer, item)
    target = await report.in_thread(
        partial(
            _target,
            storage,
            transfer.destination_node_id,
            name,
            transfer.conflict,
            written,
        )
    )
    batches = source.export_rows(ExportRequest(node_id=item.node_id, columns=columns))
    pieces = downloads.export_pieces(
        kind.file_format,
        downloads.typed_columns(columns, {column.name: column.type for column in found.columns}),
        batches,
    )
    stack = ExitStack()
    try:
        arriving = await report.in_thread(partial(stack.enter_context, storage.incoming(target)))
        rows = 0
        try:
            async for piece, count in pieces:
                if transfer.bytes_done + len(piece) > MAX_TRANSFER_BYTES:
                    raise TransferStopped(say(TOO_LARGE[kind.file_format]))
                await report.in_thread(partial(arriving.write, piece))
                transfer.bytes_done += len(piece)
                rows += count
                item.rows = rows
                await report.progressed()
        except ValueError as refusal:
            # What the source refused to read, in its own safe words: a folder
            # of more keys than can be listed, for one (D171).
            raise ActionRefused("not_applicable", str(refusal)) from None
        await report.in_thread(
            partial(arriving.publish, target, replace=transfer.conflict == "replace")
        )
    finally:
        await downloads.close_pieces(pieces, batches)
        await report.in_thread(stack.close)
    written.add(name)
    transfer.published += 1
    item.published_as = target.name
    item.published_id = node_id_of(target)
    item.arrived = 1
    item.outcome = "done"


class RelationParquet(RelationCsv):
    """A table pasted into a folder as a Parquet file, typed from its columns (D547).

    D165 in every respect but the bytes. Not a link's kind: a link plans on
    what a file reads back as, and a CSV's is text (D174).
    """

    name: PasteKindName = "relation_parquet"
    title = N_("Save as Parquet")
    doing = N_("Saving as Parquet")
    pipelines = False
    file_format: TableFileFormat = "parquet"


class RowsNewFile(RelationCsv):
    """Rows of any source saved as a CSV file in a folder, by a job (D45).

    What Save as a file asks for past one request's ceiling: the columns
    chosen and named in its window, written into the file where it is going
    as they arrive and published only whole, as D165 writes a table. Started
    by that route alone: Paste offers D165 for a table and never this.
    """

    name: PasteKindName = "rows_new_file"
    title = N_("Save as a file")
    needs = N_("Tick a file or a table readable as rows")
    can_replace = False
    pipelines = False

    def takes_from(self, source: DataAdapter) -> bool:
        return isinstance(source, SupportsFetch)

    def serves(self, source: DataAdapter, destination: DataAdapter) -> bool:
        return self.takes_from(source) and isinstance(destination, TransfersFiles)

    async def plan(
        self, source: DataAdapter, destination: DataAdapter, request: PasteRun
    ) -> TransferPlan:
        if not isinstance(source, SupportsFetch) or len(request.source_node_ids) != 1:
            raise ActionRefused("not_applicable", say("Save one table at a time"))
        if request.name is None or not request.columns:
            raise ActionRefused("not_applicable", say("Name the file and choose its columns"))
        name = csv_name(request.name)
        try:
            await imports.paired_columns(source, request.source_node_ids[0], _pairs(request.columns))
        except NodeNotFound:
            raise ActionRefused("not_applicable", say(GONE)) from None
        storage = storage_of(destination)
        try:
            folder = await to_thread.run_sync(
                _checked, storage, request.destination_node_id, [name], "refuse"
            )
        except FileExistsError:
            raise ActionRefused("conflict", say("{name} is already there", name=name)) from None
        except (OSError, ValueError):
            raise ActionRefused("not_applicable", say("The destination is unavailable")) from None
        return TransferPlan(
            items=[TransferItem(node_id=request.source_node_ids[0], name=name)],
            bytes_total=None,
            place=folder.name,
            name=name,
            columns=request.columns,
        )

    async def transfer(
        self,
        source: DataAdapter,
        destination: DataAdapter,
        transfer: Transfer,
        report: TransferReport,
    ) -> None:
        item = transfer.items[0]
        item.outcome = "running"
        transfer.current = item.name
        await report.progressed()
        try:
            await _rows_saved(source, storage_of(destination), transfer, item, report)
        except asyncio.CancelledError:
            item.outcome = "stopped"
            raise
        except TransferStopped:
            item.outcome, item.failed = "failed", 1
            raise
        except (ActionRefused, AdapterError, NodeNotFound, FileExistsError, OSError, ValueError) as failure:
            item.outcome, item.failed = "failed", 1
            reason = (
                failure.message
                if isinstance(failure, (ActionRefused, AdapterError))
                else say("The file could not be written")
            )
            item.message = _about(self, transfer, item, reason)
        transfer.current = None


def _pairs(columns: list[PasteColumn] | None) -> list[imports.ColumnPair]:
    return [imports.ColumnPair(source=c.source, target=c.target) for c in columns or []]


async def _rows_saved(
    source: DataAdapter,
    storage: Storage,
    transfer: Transfer,
    item: TransferItem,
    report: TransferReport,
) -> None:
    """Rows through their pairing into the file where it is going; published
    only whole, so a Stop or a failure leaves no file."""
    if not isinstance(source, SupportsFetch):
        raise ActionRefused("not_applicable", say("This cannot be read as rows"))
    pairs = _pairs(transfer.columns)
    columns = await imports.paired_columns(source, item.node_id, pairs)
    target = await report.in_thread(
        partial(_target, storage, transfer.destination_node_id, item.name, "refuse", set())
    )
    batches = imports.paired_batches(source, item.node_id, pairs)
    pieces = downloads.csv_pieces(columns, batches)
    stack = ExitStack()
    try:
        arriving = await report.in_thread(partial(stack.enter_context, storage.incoming(target)))
        rows = 0
        async for piece, count in pieces:
            if transfer.bytes_done + len(piece) > MAX_TRANSFER_BYTES:
                raise TransferStopped(say("The file would exceed 10 GB"))
            await report.in_thread(partial(arriving.write, piece))
            transfer.bytes_done += len(piece)
            rows += count
            item.rows = rows
            await report.progressed()
        await report.in_thread(partial(arriving.publish, target, replace=False))
    finally:
        await downloads.close_pieces(pieces, batches)
        await report.in_thread(stack.close)
    transfer.published += 1
    item.published_as = target.name
    item.published_id = node_id_of(target)
    item.arrived = 1
    item.outcome = "done"

