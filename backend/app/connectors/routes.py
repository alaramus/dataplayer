import asyncio
import json
import threading
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from functools import partial
from typing import Annotated, Any, cast

from anyio import to_thread
from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
)
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlmodel.ext.asyncio.session import AsyncSession
from starlette.background import BackgroundTask
from starlette.responses import FileResponse, StreamingResponse

from app.adapters.actions import (
    Action,
    ActionAvailability,
    ActionDownloadReady,
    ActionPreview,
    ActionResult,
    ActsOn,
    ConnectorDraft,
    FieldHints,
    NodeRefusal,
    OfferedIn,
    OffersFieldHints,
    PreparesConnector,
    Previews,
    PreviewsSet,
    ProducesDownload,
    RequiresReviewedPlan,
    SupportsActions,
    TakesFile,
    TakesNodeSet,
    TakesParams,
    UnknownAction,
    action_availability,
)
from app.adapters.cache import (
    CacheArea,
    CacheKey,
    DataCache,
    DataCacheDep,
    cached_read,
)
from app.adapters.cache_serialization import CacheFormat
from app.adapters.catalog import CatalogNode, NodeKind
from app.adapters.column_changes import (
    AddColumnRequest,
    ColumnChangeResult,
    ColumnDefaultRequest,
    ColumnNullabilityRequest,
    ColumnNullabilityResult,
    ColumnTypeChanged,
    ColumnTypeChangeResult,
    ColumnTypeRequest,
    DropColumnRequest,
    MoveColumnRequest,
    NullabilityChanged,
    RenameColumnRequest,
)
from app.adapters.constraints import (
    ConstraintCreated,
    ConstraintDropped,
    CreateConstraintRequest,
    CreateConstraintResult,
    DropConstraintRequest,
)
from app.adapters.content import (
    STREAMED_CONTENT,
    ContentConflict,
    ContentRequest,
    ContentResult,
    ContentUpdated,
    EditorContent,
    EditorContentRequest,
    ImageContent,
    UpdateContentRequest,
)
from app.adapters.credentials import PinsServerKey, ServerKey
from app.adapters.document_cards import cards
from app.adapters.documents import (
    DocumentChanged,
    DocumentChangeRequest,
    DocumentInserted,
    DocumentInsertRequest,
    DocumentsPage,
    DocumentsRequest,
    SupportsDocuments,
)
from app.adapters.export import ExportCostQuestion, ExportRequest
from app.adapters.features import SourceFeatures, SupportsSourceFeatures
from app.adapters.fetch import (
    MAX_LIMIT,
    DownloadPageRequest,
    FetchRequest,
    FetchResult,
    as_read_only,
)
from app.adapters.hypertable_design import HypertableDesignState, HypertableDesignTarget
from app.adapters.indexes import (
    CreateIndexRequest,
    CreateIndexResult,
    DropIndexRequest,
    IndexCreated,
    IndexDropped,
)
from app.adapters.operations import ProducesJob
from app.adapters.protocol import (
    AdapterError,
    ConnectionCheckResult,
    DataAdapter,
    DescribesDraft,
    MakeChoice,
    MakesSourceHere,
    NodeNotFound,
    ParsesConnectionString,
    SearchesContents,
    SupportsAddColumn,
    SupportsArrivingReferences,
    SupportsCatalog,
    SupportsColumnDefault,
    SupportsColumnNullability,
    SupportsColumnType,
    SupportsConnectionString,
    SupportsConstraints,
    SupportsContent,
    SupportsContentEdit,
    SupportsContentPreview,
    SupportsContentStream,
    SupportsCreateRelation,
    SupportsDelete,
    SupportsDropColumn,
    SupportsExport,
    SupportsFetch,
    SupportsHypertableDesign,
    SupportsIndexes,
    SupportsInsert,
    SupportsMoveColumn,
    SupportsMoveRows,
    SupportsNodePath,
    SupportsNodeSearch,
    SupportsNodeSummary,
    SupportsReferences,
    SupportsRelationModel,
    SupportsRelationModelBatch,
    SupportsRenameColumn,
    SupportsRowCards,
    SupportsTableDesign,
    SupportsUpdate,
)
from app.adapters.references import (
    ArrivingReference,
    ArrivingReferencesRequest,
    FollowReferenceRequest,
    ReferenceConnection,
    ReferencedRows,
    ReferenceTarget,
)
from app.adapters.registry import AdapterType, all_types, searches_its_catalog
from app.adapters.relation import (
    ColumnType,
    RelationModel,
    RelationModelFailure,
    RelationModelsRequest,
    RelationModelsResult,
    without_structure_changes,
)
from app.adapters.relation_changes import (
    NewRelationOptions,
)
from app.adapters.resources import ResourcesDep
from app.adapters.row_cards import RowCardsPage, SheetCard, row_cards
from app.adapters.row_commands import (
    PickedRowsTarget,
    RowCommandResult,
    SupportsPickedRows,
    SupportsRowCommands,
    UnknownRowCommand,
)
from app.adapters.search import (
    DEFAULT_MATCHES,
    MAX_MATCHES,
    MAX_QUERY_LENGTH,
    NodeSearchRequest,
    NodeSearchResult,
    SearchBounds,
)
from app.adapters.sheet_cards import sheet_card
from app.adapters.summary import NodeSummary
from app.adapters.table_design import (
    TableDesignOptions,
    TableDesignTarget,
    TablePlan,
    TablePlanRequest,
)
from app.adapters.table_files import PARQUET_MEDIA_TYPE, FileColumn, TableFileFormat
from app.adapters.terminal import OpensTerminal
from app.adapters.tunnels import ListsTunnelTargets, TunnelTarget
from app.adapters.update import (
    CellsUpdated,
    DeleteRowsRequest,
    DeleteRowsResult,
    InsertRowRequest,
    InsertRowResult,
    MoveRowsRequest,
    MoveRowsResult,
    RowConflict,
    UpdateCellRequest,
    UpdateCellResult,
    UpdateCellsRequest,
    UpdateCellsResult,
)
from app.connectors import (
    action_downloads,
    check_hosts,
    cloud_accounts,
    content_tickets,
    crud,
    declared,
    downloads,
    health,
    imports,
    ranges,
    service,
    tunnels,
)
from app.connectors.access import (
    adapter_for,
    adapter_type_or_422,
    context_for,
    get_or_404,
    resolve,
    resolve_adapter,
    resolve_source,
)
from app.connectors.action_lookup import (
    ACTION_NEEDS,
    ActionRequest,
    acting_or_501,
    action_for_node,
    allowed_or_403,
    available_or_422,
    perform,
)
from app.connectors.models import (
    Connector,
    ConnectorCreate,
    ConnectorPublic,
    ConnectorsPublic,
    ConnectorUpdate,
    GrantPublic,
    GrantsPublic,
    GrantWrite,
)
from app.connectors.names import NamesChanged, NamesChangedDep
from app.core.access import Access, at_least
from app.core.config import settings
from app.core.db import SessionDep
from app.core.problems import Problem, ProblemDetail
from app.core.schemas import Message, get_datetime_utc, refusal_sentence
from app.core.translation import current_language, say, say_if, say_schema
from app.realtime.topics import TopicsDep
from app.users import storage
from app.users.deps import CurrentUser, get_current_user
from app.users.models import User

router = APIRouter(prefix="/connectors", tags=["connectors"])
CATALOG_CACHE_FORMAT: CacheFormat[list[CatalogNode]] = CacheFormat(list[CatalogNode])
FETCH_CACHE_FORMAT: CacheFormat[FetchResult] = CacheFormat(FetchResult)
RELATION_MODEL_CACHE_FORMAT: CacheFormat[RelationModel] = CacheFormat(RelationModel)
RELATION_MODELS_CACHE_FORMAT: CacheFormat[RelationModelsResult] = CacheFormat(
    RelationModelsResult
)


class _IncompleteRelationModels(Exception):
    """Carry partial reads out of the loader without storing their failures."""

    def __init__(self, result: RelationModelsResult) -> None:
        super().__init__("Relation model batch contained failures")
        self.result = result


def _cache_key(
    current_user: User,
    connector_id: uuid.UUID,
    area: CacheArea,
    request: str,
) -> CacheKey:
    return CacheKey(current_user.id, connector_id, area, request, current_language.get())


async def _relation_models_one_by_one(
    adapter: SupportsRelationModel, node_ids: list[str]
) -> RelationModelsResult:
    semaphore = asyncio.Semaphore(4)

    async def read_one(
        node_id: str,
    ) -> tuple[RelationModel | None, RelationModelFailure | None]:
        async with semaphore:
            try:
                return await adapter.relation_model(node_id), None
            except (NodeNotFound, ValueError) as exc:
                return None, RelationModelFailure(node_id=node_id, message=str(exc))
            except AdapterError as exc:
                return None, RelationModelFailure(node_id=node_id, message=exc.message)

    reads = await asyncio.gather(*(read_one(node_id) for node_id in node_ids))
    return RelationModelsResult(
        models=[model for model, _ in reads if model is not None],
        failures=[failure for _, failure in reads if failure is not None],
    )


async def _relation_models_for_request(
    adapter: SupportsRelationModel, request: RelationModelsRequest
) -> RelationModelsResult:
    if not isinstance(adapter, SupportsRelationModelBatch):
        return await _relation_models_one_by_one(adapter, request.node_ids)
    try:
        described = await adapter.relation_models_for_nodes(request)
    except AdapterError as exc:
        # The whole set shares one five-second snapshot; on a busy server that
        # can run out where each relation on its own would not, so a timeout
        # falls back to single reads with a budget each (D246).
        if exc.error_kind != "timeout":
            raise
        return await _relation_models_one_by_one(adapter, request.node_ids)

    requested = set(request.node_ids)
    by_id = {
        model.node_id: model for model in described if model.node_id in requested
    }
    failures = [
        RelationModelFailure(node_id=node_id, message=str(NodeNotFound(node_id)))
        for node_id in request.node_ids
        if node_id not in by_id
    ]
    return RelationModelsResult(
        models=[by_id[node_id] for node_id in request.node_ids if node_id in by_id],
        failures=failures,
    )


async def _invalidate_after[T](
    run: Callable[[], Awaitable[T]], data_cache: DataCache, connector_id: uuid.UUID,
    *, even_on_failure: bool = False, names: NamesChanged | None = None,
    renames: bool = False,
) -> T:
    """`run`, then the read cache emptied; with `names`, the search told when
    the run created, replaced or reloaded nodes (D216) — or failed part way."""
    succeeded = False
    result: T | None = None
    try:
        result = await run()
        succeeded = True
        return result
    finally:
        if succeeded or even_on_failure:
            await data_cache.invalidate_connector(connector_id)
            if names is not None and (renames or not succeeded or _renames(result)):
                await names(connector_id)


def _renames(result: object) -> bool:
    """Whether an action's result says nodes were created, replaced or reloaded."""
    if not isinstance(result, ActionResult):
        return False
    return bool(result.made_node_ids or result.replacement or result.reload_node_ids)


def _split_or_422(
    adapter_type: AdapterType, options: dict[str, Any]
) -> tuple[dict[str, Any], bytes]:
    try:
        return service.split_options(adapter_type, options)
    except ValidationError as exc:
        raise HTTPException(
            status_code=422,
            detail=[
                {
                    "loc": ["body", "options", *error["loc"]],
                    "msg": refusal_sentence(error),
                    "type": error["type"],
                }
                for error in exc.errors()
            ],
        )


async def _public(
    session: AsyncSession, connector: Connector, access: Access
) -> ConnectorPublic:
    """A connection as the caller sees it, including what they may do with it."""
    owner_email: str | None = None
    if access != "own":
        owner = await session.get(User, connector.owner_id)
        owner_email = owner.email if owner is not None else None
    return ConnectorPublic.model_validate(
        connector, update={"access": access, "owner_email": owner_email}
    )


@router.get("/content-files/{ticket}", include_in_schema=False)
async def preview_content_file(
    session: SessionDep,
    resources: ResourcesDep,
    ticket: str,
) -> Response:
    """Redeem one short-lived inline-preview ticket."""
    claims = content_tickets.read_content_ticket(ticket)
    # The purpose is checked, not merely the signature: a ticket minted for the
    # ranged route of D52 is not authority for bytes held whole.
    if not isinstance(claims, content_tickets.ImagePreviewClaims):
        raise Problem(404, "connectors.content_not_found")
    user = await session.get(User, claims.user_id)
    if user is None or not user.is_active:
        raise Problem(404, "connectors.content_not_found")

    adapter = await adapter_for(
        session, claims.connector_id, user, resources, requires="read"
    )
    try:
        if not isinstance(adapter, SupportsContentPreview):
            raise Problem(501, "connectors.no_content_previews", error_kind="config")
        preview = await adapter.preview_content(
            ContentRequest(
                node_id=claims.node_id,
                representation=claims.representation,
            )
        )
        return Response(
            content=preview.body,
            media_type=preview.media_type,
            headers={
                "Cache-Control": "private, no-store",
                "Content-Disposition": content_tickets.content_disposition(
                    preview.filename, inline=True
                ),
                "X-Content-Type-Options": "nosniff",
            },
        )
    except ValueError as exc:
        raise Problem(404, "connectors.content_not_found") from exc
    except AdapterError as exc:
        raise HTTPException(
            status_code=502,
            detail={"message": exc.message, "error_kind": exc.error_kind},
        ) from exc


@router.get("/content-streams/{ticket}", include_in_schema=False)
async def stream_content_file(
    session: SessionDep,
    resources: ResourcesDep,
    ticket: str,
    request: Request,
) -> Response:
    """Redeem one short-lived stream ticket, answering `Range` (D52).

    The HTTP is here and the bytes are the source's: one range is parsed
    against the size the source states, and the source is asked only for the
    bytes between two offsets. A player asks for the end of a file before it
    asks for the beginning, so an answer of the whole body every time would
    mean downloading a recording to hear its last second.
    """
    claims = content_tickets.read_content_ticket(ticket)
    if not isinstance(claims, content_tickets.ContentStreamClaims):
        raise Problem(404, "connectors.content_not_found")
    user = await session.get(User, claims.user_id)
    if user is None or not user.is_active:
        raise Problem(404, "connectors.content_not_found")

    adapter = await adapter_for(
        session, claims.connector_id, user, resources, requires="read"
    )
    if not isinstance(adapter, SupportsContentStream):
        raise Problem(501, "connectors.no_content_stream", error_kind="config")
    try:
        stream = await adapter.open_content_stream(
            ContentRequest(
                node_id=claims.node_id, representation=claims.representation
            )
        )
    except ValueError as exc:
        raise Problem(404, "connectors.content_not_found") from exc
    except AdapterError as exc:
        raise HTTPException(
            status_code=502,
            detail={"message": exc.message, "error_kind": exc.error_kind},
        ) from exc

    headers = {
        "Accept-Ranges": "bytes",
        "Cache-Control": "private, no-store",
        "Content-Disposition": content_tickets.content_disposition(
            stream.filename, inline=True
        ),
        "X-Content-Type-Options": "nosniff",
    }
    try:
        wanted = ranges.parse_range(
            request.headers.get("range"), stream.size_bytes
        )
    except ranges.UnsatisfiableRange:
        headers["Content-Range"] = f"bytes */{stream.size_bytes}"
        raise Problem(416, "connectors.range_not_satisfiable", headers=headers) from None

    if wanted is None:
        return StreamingResponse(
            stream.read(0, max(stream.size_bytes - 1, 0)),
            media_type=stream.media_type,
            headers={**headers, "Content-Length": str(stream.size_bytes)},
        )
    return StreamingResponse(
        stream.read(wanted.start, wanted.end),
        status_code=206,
        media_type=stream.media_type,
        headers={
            **headers,
            "Content-Length": str(wanted.length),
            "Content-Range": wanted.content_range(stream.size_bytes),
        },
    )


@router.get("/action-downloads/{ticket}", include_in_schema=False)
async def download_action_result(
    session: SessionDep,
    resources: ResourcesDep,
    ticket: str,
) -> StreamingResponse:
    """Redeem one source action ticket after rechecking access and targets."""
    claims = action_downloads.read_action_download_ticket(ticket)
    if claims is None:
        raise Problem(404, "connectors.download_not_found")
    user = await session.get(User, claims.user_id)
    if user is None or not user.is_active:
        raise Problem(404, "connectors.download_not_found")

    adapter, access = await resolve_adapter(
        session, claims.connector_id, user, resources, requires="read"
    )
    action = await _action_for_nodes(
        acting_or_501(adapter), claims.action_name, claims.node_ids
    )
    allowed_or_403(action, access)
    if not isinstance(action, ProducesDownload):
        raise Problem(415, "actions.no_download", action=say(action.title))
    prepared = await perform(
        lambda: action.download(claims.node_ids, claims.params)
    )
    return StreamingResponse(
        prepared.body,
        media_type=prepared.metadata.media_type,
        headers={
            "Cache-Control": "private, no-store",
            "Content-Disposition": content_tickets.content_disposition(
                prepared.metadata.filename, inline=False
            ),
            "Content-Length": str(prepared.metadata.size_bytes),
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/export-downloads/{ticket}", response_class=FileResponse)
async def download_finished_export(ticket: str) -> FileResponse:
    """Redeem a short-lived ticket for one finished export.

    Two places a signed claim may name, and the difference is whose the file
    is: one written to be kept is in the user's own directory and stays; one
    written only to be handed over is outside it and is taken away as soon as
    it has been sent.
    """
    claims = downloads.read_export_ticket(ticket)
    if claims is None:
        raise Problem(404, "connectors.export_not_found")
    scratch = await to_thread.run_sync(
        lambda: downloads.scratch_export_path(claims)
    )
    path = scratch or await to_thread.run_sync(
        lambda: downloads.stored_export_path(
            storage.home_dir(claims.user_id), claims
        )
    )
    if path is None:
        raise Problem(404, "connectors.export_not_found")
    return FileResponse(
        path,
        media_type=downloads.media_type_of(path),
        filename=path.name,
        headers={"Cache-Control": "private, no-store"},
        background=(
            BackgroundTask(downloads.forget_scratch, path)
            if scratch is not None
            else None
        ),
    )


@router.post("/", response_model=ConnectorPublic)
async def create_connector(
    session: SessionDep, current_user: CurrentUser, connector_in: ConnectorCreate
) -> Any:
    """
    Create a new connector.
    """
    adapter_type = adapter_type_or_422(connector_in.adapter_type)
    # A type without faces is its own card, keyed by its name (D264); that card
    # is the type itself, so nothing is kept.
    face = None if connector_in.face == adapter_type.name and not adapter_type.faces else connector_in.face
    if face is not None and face not in {known.key for known in adapter_type.faces}:
        raise HTTPException(
            status_code=422,
            detail=[{"loc": ["body", "face"], "msg": "Unknown card", "type": "value_error"}],
        )
    config, secrets = _split_or_422(adapter_type, connector_in.options)
    await cloud_accounts.check_references(session, current_user.id, adapter_type, config)
    connector = await crud.create(
        session,
        name=connector_in.name,
        adapter_type=adapter_type.name,
        config=config,
        secrets=secrets,
        owner_id=current_user.id,
        execution_policy=connector_in.execution_policy,
        tab_color=connector_in.tab_color,
        cache_ttl_seconds=connector_in.cache_ttl_seconds,
        allow_third_party_transfer=connector_in.allow_third_party_transfer,
        face=face,
    )
    return await _public(session, connector, "own")


class MadeHereRequest(BaseModel):
    """A new source to make on this server, and the connection to keep for it.

    `choice` is what the person decided; a choice left empty is the type's to
    make, as a service started automatically is (D263).
    """

    model_config = ConfigDict(extra="forbid")

    adapter_type: str
    choice: MakeChoice = Field(default_factory=MakeChoice)


@router.post("/made-here", response_model=ConnectorPublic)
async def make_connector_here(
    session: SessionDep, current_user: CurrentUser, body: MadeHereRequest
) -> Any:
    """
    Make a new source of a type that needs no server, and its connection.

    The counterpart of starting a service here (D80) for a type that starts
    nothing — a SQLite file in the owner's storage (D263). Done at once rather
    than as a job: there is nothing to pull and nothing to wait for.
    """
    adapter_type = adapter_type_or_422(body.adapter_type)
    driver = adapter_type.adapter_class
    if not issubclass(driver, MakesSourceHere):
        raise Problem(501, "connectors.not_made_here", error_kind="config")
    home_dir = context_for(current_user.id).home_dir
    try:
        made = await to_thread.run_sync(partial(driver.make_source_here, home_dir, body.choice))
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=[{"loc": ["body", "choice"], "msg": str(exc), "type": "value_error"}],
        ) from None
    try:
        config, secrets = _split_or_422(adapter_type, made.options)
        connector = await crud.create(
            session,
            name=made.name,
            adapter_type=adapter_type.name,
            config=config,
            secrets=secrets,
            owner_id=current_user.id,
        )
    except BaseException:
        # A file no connection holds is a file nobody asked for.
        await to_thread.run_sync(partial(driver.unmake_source_here, home_dir, made))
        raise
    return await _public(session, connector, "own")


@router.get("/", response_model=ConnectorsPublic)
async def read_connectors(
    session: SessionDep, current_user: CurrentUser, skip: int = 0, limit: int = 100
) -> Any:
    """
    Retrieve connectors.
    """
    connectors, count = await crud.list_for(
        session, user=current_user, skip=skip, limit=limit
    )
    return ConnectorsPublic(
        data=[
            ConnectorPublic.model_validate(
                connector, update={"access": access, "owner_email": owner_email}
            )
            for connector, access, owner_email in connectors
        ],
        count=count,
    )


@router.get("/{connector_id}", response_model=ConnectorPublic)
async def read_connector(
    session: SessionDep, current_user: CurrentUser, connector_id: uuid.UUID
) -> Any:
    """
    Get connector by ID.
    """
    connector, access = await resolve(
        session, connector_id, current_user, requires="read"
    )
    return await _public(session, connector, access)


@router.patch("/{connector_id}", response_model=ConnectorPublic)
async def update_connector(
    session: SessionDep,
    current_user: CurrentUser,
    data_cache: DataCacheDep,
    connector_id: uuid.UUID,
    connector_in: ConnectorUpdate,
) -> Any:
    """
    Update a connector.
    """
    connector = await get_or_404(
        session, connector_id, current_user, requires="own"
    )

    if connector_in.name is not None:
        connector.name = connector_in.name

    # An explicit null restores the theme; an omitted field keeps the color.
    if "tab_color" in connector_in.model_fields_set:
        connector.tab_color = connector_in.tab_color

    if connector_in.enabled is not None:
        connector.enabled = connector_in.enabled

    if connector_in.execution_policy is not None:
        # Only reachable by the owner: this route asks for `own` above.
        connector.execution_policy = connector_in.execution_policy

    if connector_in.allow_third_party_transfer is not None:
        # The owner's alone for the same reason (D135).
        connector.allow_third_party_transfer = connector_in.allow_third_party_transfer

    # An explicit null hands the window back to the source; an omitted field
    # leaves it alone. The same distinction `tab_color` makes above, for the
    # same reason: null is an answer here rather than the absence of one.
    if "cache_ttl_seconds" in connector_in.model_fields_set:
        connector.cache_ttl_seconds = connector_in.cache_ttl_seconds

    if connector_in.options is not None:
        adapter_type = adapter_type_or_422(connector.adapter_type)
        options = service.fill_missing_secrets(
            adapter_type, connector_in.options, connector.secrets
        )
        connector.config, connector.secrets = _split_or_422(adapter_type, options)
        await cloud_accounts.check_references(
            session, connector.owner_id, adapter_type, connector.config
        )

    connector.updated_at = get_datetime_utc()
    saved = await crud.save(session, connector=connector)
    await data_cache.invalidate_connector(connector_id)
    return await _public(session, saved, "own")


@router.delete("/{connector_id}")
async def delete_connector(
    session: SessionDep,
    current_user: CurrentUser,
    data_cache: DataCacheDep,
    connector_id: uuid.UUID,
    with_file: bool = False,
) -> Message:
    """
    Delete a connector, and with `with_file` the file in the owner's storage
    it holds (D356).
    """
    connector = await get_or_404(
        session, connector_id, current_user, requires="own"
    )
    carried = (await tunnels.uses(session, current_user.id)).get(connector.id, [])
    if carried:
        names = ", ".join(use.name for use in carried)
        raise Problem(409, "connectors.tunnel_in_use", names=names)
    if with_file:
        await _remove_held_file(session, current_user, connector)
    await crud.delete(session, connector=connector)
    await data_cache.invalidate_connector(connector_id)
    return Message(message=say("Connector deleted successfully"))


async def _remove_held_file(
    session: AsyncSession, current_user: User, connector: Connector
) -> None:
    """The file goes first, so a refusal leaves both where they were. Another
    connection of the owner's on the same file is a reason to keep it."""
    driver = adapter_type_or_422(connector.adapter_type).adapter_class
    if not issubclass(driver, MakesSourceHere):
        raise Problem(422, "connectors.no_file_to_remove", error_kind="config")
    path = driver.source_file_here(connector.config)
    if path is None:
        raise Problem(422, "connectors.no_file_to_remove", error_kind="config")
    others = [
        other.name
        for other in await crud.visible_of(session, user_id=current_user.id)
        if other.id != connector.id
        and other.owner_id == current_user.id
        and other.adapter_type == connector.adapter_type
        and driver.source_file_here(other.config) == path
    ]
    if others:
        raise Problem(409, "connectors.file_shared", names=", ".join(others))
    home_dir = context_for(current_user.id).home_dir
    try:
        await to_thread.run_sync(partial(driver.remove_source_here, home_dir, path))
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=[{"loc": ["query", "with_file"], "msg": str(exc), "type": "value_error"}],
        ) from None


class ConnectionCheckRequest(BaseModel):
    adapter_type: str
    options: dict[str, Any]
    connector_id: uuid.UUID | None = None


async def _draft_adapter(
    session: AsyncSession, current_user: User, body: ConnectionCheckRequest
) -> tuple[DataAdapter, dict[str, Any]]:
    """Build an adapter from form values, filling in secrets not retyped.

    Shared by the two routes that read a draft: checking it and describing it
    ask the same question of the same values, and a second copy of this would
    be a second place for the secret substitution to be forgotten.

    No pooling: a draft has no identity to key a pool by, and a check is meant
    to exercise the credentials rather than reuse a connection.
    """
    adapter_type = adapter_type_or_422(body.adapter_type)
    options = body.options
    if body.connector_id is not None:
        # `own`, not `read`: every other option is the caller's, the host
        # included, so a grantee could have the owner's password sent to a
        # server of their own (D33). A grantee checks the stored connection.
        connector = await get_or_404(
            session, body.connector_id, current_user, requires="own"
        )
        options = service.fill_missing_secrets(adapter_type, options, connector.secrets)

    try:
        return (
            service.build_adapter(
                adapter_type, options, context_for(current_user.id)
            ),
            options,
        )
    except ValidationError as exc:
        raise HTTPException(
            status_code=422,
            detail=[
                {
                    "loc": ["body", "options", *error["loc"]],
                    "msg": refusal_sentence(error),
                    "type": error["type"],
                }
                for error in exc.errors()
            ],
        )


class ConnectionCheckReport(ConnectionCheckResult):
    """A check somebody pressed for, with what the source says it is.

    The result itself is what the monitor's rounds produce for a coloured dot
    (D19), and they stay exactly that: nothing behind a dot reads a version,
    and a second query per connection per round is a cost with no reader. This
    is the answer to a button, which has one.
    """

    features: SourceFeatures | None = None


async def _reported(
    adapter: DataAdapter, result: ConnectionCheckResult
) -> ConnectionCheckReport:
    """The check, plus what the source will say about itself.

    Only after a working check, and never at its expense: whether the
    connection works is what was asked, and a source that will not say what it
    is running has still answered that.
    """
    report = ConnectionCheckReport.model_validate(result.model_dump())
    if not result.ok or not isinstance(adapter, SupportsSourceFeatures):
        return report
    try:
        report.features = await adapter.source_features()
    except (AdapterError, ValueError):
        report.features = None
    return report


async def _refused_check(
    adapter_type: AdapterType, options: dict[str, Any]
) -> ConnectionCheckReport | None:
    """The check refused by the installation's host list, before it dials (D2)."""
    refused = await check_hosts.refused_host(adapter_type, options)
    if refused is None:
        return None
    return ConnectionCheckReport(
        ok=False,
        message=say(
            "This installation may check connections only to the hosts it lists; "
            "{refused} is not one of them",
            refused=refused,
        ),
        error_kind="config",
    )


@router.post("/check-draft", response_model=ConnectionCheckReport)
async def check_draft(
    session: SessionDep, current_user: CurrentUser, body: ConnectionCheckRequest
) -> Any:
    """
    Check a connection from form values, without storing anything.

    When connector_id is supplied, secret fields missing from the body are taken
    from the stored connector: the owner edits the port without retyping the
    password. Only the owner: anyone else is refused with 403.
    """
    adapter, options = await _draft_adapter(session, current_user, body)
    refused = await _refused_check(adapter_type_or_422(body.adapter_type), options)
    if refused is not None:
        return refused
    return await _reported(adapter, await adapter.check_connection())


class ConnectionDescription(BaseModel):
    connection_string: str


@router.post("/describe-draft", response_model=ConnectionDescription)
async def describe_draft(
    session: SessionDep, current_user: CurrentUser, body: ConnectionCheckRequest
) -> Any:
    """
    Compose the connection string of a draft, without connecting to anything.

    Read by the form as it is filled in, so it opens nothing and costs the
    server only the string it builds. Composed here rather than on the client
    because the rule for building it belongs to the driver, and because this
    is already the layer obliged to keep the password out of what it answers.

    Answers for a form that does not validate yet as well. Defaults put a host
    and a port there before anything is typed, and that is already an address
    worth showing; the alternative was a client that composed one itself, and
    a second implementation of the driver's grammar drifts from it in the
    quoting first. What the source cannot say yet is an empty string — a
    source with no address at all is still the 501, which is a different
    answer and stays one.
    """
    driver = adapter_type_or_422(body.adapter_type).adapter_class
    if not issubclass(driver, SupportsConnectionString):
        raise Problem(501, "connectors.no_connection_string", error_kind="config")
    try:
        adapter, _options = await _draft_adapter(session, current_user, body)
    except HTTPException as exc:
        # Not filled in yet is not the same as wrong: the driver is asked what
        # it can write from what there is, and answers None while that is
        # nothing at all.
        if exc.status_code != 422 or not issubclass(driver, DescribesDraft):
            raise
        drafted = driver.draft_connection_string(body.options)
        return ConnectionDescription(connection_string=drafted or "")
    # Cast rather than a second check: the class was asked above, and an
    # adapter built from it cannot have lost the capability on the way.
    return ConnectionDescription(
        connection_string=cast(SupportsConnectionString, adapter).connection_string()
    )


class ServerKeyRequest(BaseModel):
    adapter_type: str
    options: dict[str, Any]
    # Whether to ask the server now, or only to describe what the form holds.
    # Describing opens nothing, so the form can say what it trusts as it opens.
    fetch: bool = False


class ServerKeyReport(BaseModel):
    """What a connection trusts, and what the server presents (D145)."""

    pinned: ServerKey | None
    presented: ServerKey | None = None
    # Whether the two are the same key, judged here rather than on the client
    # so there is one comparison. None while either is missing.
    matches: bool | None = None


@router.post(
    "/server-key",
    response_model=ServerKeyReport,
    dependencies=[Depends(get_current_user)],
)
async def describe_server_key(body: ServerKeyRequest) -> Any:
    """
    The server key a draft trusts, and when asked, the key the server presents.

    Asking the server sends nothing but a greeting: the key is exchanged
    before anybody signs in, so a person sees what a server is before any
    password or key reaches it. The address comes from the client, as it does
    for a draft check — the same known deviation of D2.
    """
    driver = adapter_type_or_422(body.adapter_type).adapter_class
    if not issubclass(driver, PinsServerKey):
        raise Problem(501, "connectors.no_server_key", error_kind="config")
    try:
        pinned = driver.pinned_server_key(body.options)
        presented = (
            await driver.presented_server_key(body.options) if body.fetch else None
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    except AdapterError as exc:
        raise HTTPException(
            status_code=502,
            detail={"message": exc.message, "error_kind": exc.error_kind},
        ) from exc
    return ServerKeyReport(
        pinned=pinned,
        presented=presented,
        matches=(
            None
            if pinned is None or presented is None
            else pinned.fingerprint == presented.fingerprint
        ),
    )


class ConnectionStringRequest(BaseModel):
    adapter_type: str
    url: str


class ParsedOptions(BaseModel):
    """Form values, in the shape the type's own schema declares."""

    options: dict[str, Any]


# Authentication is declared on the route rather than taken as an argument:
# nothing here reads the user — the question is about a type of source, not
# about anything of theirs — and an unused argument is a ruff error.
@router.post(
    "/parse-url",
    response_model=ParsedOptions,
    dependencies=[Depends(get_current_user)],
)
async def parse_url(body: ConnectionStringRequest) -> Any:
    """
    Take a pasted connection string apart into the fields of the form.

    Asked of the *type*: there are no options yet, and this is what produces
    them, so the question goes to the driver class exactly as `action_types`
    does. Nothing is opened, and nothing is stored.

    The driver names the way of connecting as well as the address — a form
    inferring it from the presence of a password would be a rule about
    authentication living in a component that knows nothing about it.

    The password in the answer discloses nothing: the client sent that very
    string a moment ago. It must not be written to a log, all the same.
    """
    adapter_type = adapter_type_or_422(body.adapter_type)
    driver = adapter_type.adapter_class
    if not issubclass(driver, ParsesConnectionString):
        raise Problem(501, "connectors.no_connection_string", error_kind="config")
    try:
        return ParsedOptions(options=driver.options_from_url(body.url))
    except ValueError as exc:
        # The driver's own message, which is written not to quote the string
        # back: a rejected one may still have carried a password.
        raise HTTPException(
            status_code=422,
            detail=[{"loc": ["body", "url"], "msg": str(exc), "type": "value_error"}],
        ) from None


class ConnectionStringDetectionRequest(BaseModel):
    url: str


class DetectedConnectionString(BaseModel):
    """The one source type that reads a pasted string, and what it made of it."""

    adapter_type: str
    options: dict[str, Any]


@router.post(
    "/detect-connection-string",
    response_model=DetectedConnectionString,
    dependencies=[Depends(get_current_user)],
)
async def detect_connection_string(body: ConnectionStringDetectionRequest) -> Any:
    """
    Say which kind of source a pasted connection string belongs to (D550).

    Asked before any type is chosen — the catalog's paste box — so there is
    no `adapter_type` to ask. Every type that takes a string apart is asked,
    and exactly one must answer: none is unknown, more than one is ambiguous
    (`http://` is ClickHouse's interface and an S3 endpoint, `host:port` is a
    broker and a ZooKeeper ensemble of one). A screen that guessed the type
    from the scheme would be a second parser of every grammar (D17).

    A driver's refusal is its own business and is not shown: the string is
    not this driver's address, so its sentence would only say so in words
    about another source. Nothing is opened, and the string — which may carry
    a password — is never quoted back.
    """
    found: list[tuple[str, dict[str, Any]]] = []
    for adapter_type in all_types():
        driver = adapter_type.adapter_class
        if not issubclass(driver, ParsesConnectionString):
            continue
        try:
            found.append((adapter_type.name, driver.options_from_url(body.url)))
        except ValueError:
            continue
    if not found:
        raise Problem(422, "connectors.connection_string_unknown", error_kind="config")
    if len(found) > 1:
        raise Problem(422, "connectors.connection_string_ambiguous", error_kind="config")
    name, options = found[0]
    return DetectedConnectionString(adapter_type=name, options=options)


@router.post("/{connector_id}/check", response_model=ConnectionCheckReport)
async def check_connector(
    session: SessionDep,
    current_user: CurrentUser,
    connector_id: uuid.UUID,
    topics: TopicsDep,
) -> Any:
    """
    Check the connection of a stored connector.
    """
    adapter = await adapter_for(
        session, connector_id, current_user, requires="read"
    )
    connector = await get_or_404(
        session, connector_id, current_user, requires="read"
    )
    refused = await _refused_check(
        adapter_type_or_422(connector.adapter_type),
        service.merge_options(connector.config, connector.secrets),
    )
    if refused is not None:
        return refused
    result = await adapter.check_connection()
    # Told to whoever is watching, so that pressing the button and the dot on
    # the same connection cannot end up saying different things. The dot is
    # told the result and not the report: what the source is running is for
    # the person who pressed the button.
    await health.announce_check(topics, current_user.id, connector_id, result)
    return await _reported(adapter, result)


@router.post("/{connector_id}/fetch", response_model=FetchResult)
async def fetch_rows(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    data_cache: DataCacheDep,
    response: Response,
    connector_id: uuid.UUID,
    request: FetchRequest,
    refresh: bool = False,
) -> Any:
    """
    Read a page of rows from a relation named by request.node_id.
    """
    source = await resolve_source(
        session, connector_id, current_user, resources, requires="read"
    )
    adapter, access = source.adapter, source.access
    if not isinstance(adapter, SupportsFetch):
        raise Problem(501, "connectors.no_reading_rows", error_kind="config")
    try:
        result = await cached_read(
            data_cache=data_cache,
            adapter=adapter,
            key=_cache_key(
                current_user, connector_id, "fetch", request.model_dump_json()
            ),
            refresh=refresh,
            response=response,
            load=lambda: adapter.fetch(request),
            cache_format=FETCH_CACHE_FORMAT,
            cache_ttl_seconds=source.cache_ttl_seconds,
        )
        result = result.model_copy(
            update={
                # After the cache with everything else here, and for the same
                # reason: what a source produced is the same page for everyone,
                # and which references this person has drawn over it is not
                # (D106).
                "references": [
                    *result.references,
                    *await declared.references_for(
                        session,
                        user=current_user,
                        connector_id=connector_id,
                        node_id=request.node_id,
                    ),
                ],
                "export_supported": isinstance(adapter, SupportsExport),
                "export_reason": (
                    None
                    if isinstance(adapter, SupportsExport)
                    else say("This source cannot export all matching rows")
                ),
                # What this relation offers to do to selected rows. Asked of
                # the composed adapter for the reason export is: a capability
                # belongs to the whole source, not to the module that read the
                # page (D70). Filtered by what the caller holds, so a command
                # nobody may run is not drawn at all.
                "row_commands": [
                    command
                    for command in (
                        adapter.row_commands(request.node_id)
                        if isinstance(adapter, SupportsRowCommands)
                        else []
                    )
                    if at_least(access, command.requires)
                ],
                "picked_rows_actions": [
                    offered
                    for offered in (
                        adapter.picked_rows_actions(request.node_id)
                        if isinstance(adapter, SupportsPickedRows)
                        else []
                    )
                    if at_least(access, offered.requires)
                ],
            }
        )
        # After the cache and not before it: the page a source produced is the
        # same page for everyone, and what one caller may do with it is not.
        if not at_least(access, "write"):
            return as_read_only(result, say("You have read-only access to this connection"))
        if not at_least(access, "structure"):
            # Moving a column changes the relation's shape, which is the
            # level the column routes ask for; rows may still be moved.
            result = result.model_copy(update={"move_columns_supported": False})
        return result
    except NodeNotFound as exc:
        raise HTTPException(status_code=404, detail={"message": str(exc)}) from exc
    except ValueError as exc:
        # A column the relation does not have. Caught before any SQL is built,
        # so this is a bad request rather than an upstream failure.
        raise HTTPException(
            status_code=422,
            detail=[{"loc": ["body"], "msg": str(exc), "type": "value_error"}],
        )
    except AdapterError as exc:
        raise HTTPException(
            status_code=502,
            detail={"message": exc.message, "error_kind": exc.error_kind},
        )


@router.post("/{connector_id}/row-cards", response_model=RowCardsPage)
async def read_row_cards(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    data_cache: DataCacheDep,
    response: Response,
    connector_id: uuid.UUID,
    request: FetchRequest,
    refresh: bool = False,
) -> Any:
    """
    The grid's page of rows, each drawn as a card (D543).

    Read through the cache under the key `/fetch` uses, so the cards and the
    table over the same request are one page read once.
    """
    source = await resolve_source(
        session, connector_id, current_user, resources, requires="read"
    )
    adapter, access = source.adapter, source.access
    if not isinstance(adapter, SupportsFetch):
        raise Problem(501, "connectors.no_reading_rows", error_kind="config")
    card = adapter.row_card(request.node_id) if isinstance(adapter, SupportsRowCards) else None
    if isinstance(card, SheetCard):
        # One card holds the whole report, under the table's filters and order.
        request = request.model_copy(update={"offset": 0, "limit": MAX_LIMIT})
    asked = request
    try:
        result = await cached_read(
            data_cache=data_cache,
            adapter=adapter,
            key=_cache_key(
                current_user, connector_id, "fetch", asked.model_dump_json()
            ),
            refresh=refresh,
            response=response,
            load=lambda: adapter.fetch(asked),
            cache_format=FETCH_CACHE_FORMAT,
            cache_ttl_seconds=source.cache_ttl_seconds,
        )
    except NodeNotFound as exc:
        raise HTTPException(status_code=404, detail={"message": str(exc)}) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=[{"loc": ["body"], "msg": str(exc), "type": "value_error"}],
        ) from exc
    except AdapterError as exc:
        raise HTTPException(
            status_code=502,
            detail={"message": exc.message, "error_kind": exc.error_kind},
        ) from exc
    if isinstance(card, SheetCard):
        return sheet_card(result, card)
    # What the grid offers on a row, filtered by what the caller holds as the
    # fetch route filters it, so a card offers no more than its row (D70).
    commands = [
        command
        for command in (
            adapter.row_commands(request.node_id)
            if isinstance(adapter, SupportsRowCommands)
            else []
        )
        if at_least(access, command.requires)
    ]
    return row_cards(result, card, request.offset, commands)


@router.post("/{connector_id}/content", response_model=ContentResult)
async def read_content(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    connector_id: uuid.UUID,
    request: ContentRequest,
) -> Any:
    """Read the requested bounded, content-native representation of a node."""
    adapter = await adapter_for(
        session, connector_id, current_user, resources, requires="read"
    )
    if not isinstance(adapter, SupportsContent):
        raise Problem(501, "connectors.no_content_viewers", error_kind="config")
    try:
        result = await adapter.read_content(request)
        if isinstance(result, ImageContent):
            if not isinstance(adapter, SupportsContentPreview):
                raise Problem(501, "connectors.no_content_previews", error_kind="config")
            ticket = content_tickets.issue_content_ticket(
                user_id=current_user.id,
                connector_id=connector_id,
                node_id=request.node_id,
            )
            return result.model_copy(
                update={"preview_url": content_tickets.content_ticket_url(ticket)}
            )
        if isinstance(result, STREAMED_CONTENT):
            if not isinstance(adapter, SupportsContentStream):
                raise Problem(501, "connectors.no_content_stream", error_kind="config")
            stream_ticket = content_tickets.issue_stream_ticket(
                representation=result.kind,
                user_id=current_user.id,
                connector_id=connector_id,
                node_id=request.node_id,
            )
            return result.model_copy(
                update={
                    "stream_url": content_tickets.content_stream_url(stream_ticket)
                }
            )
        return result
    except NodeNotFound as exc:
        raise HTTPException(status_code=404, detail={"message": str(exc)}) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=[{"loc": ["body"], "msg": str(exc), "type": "value_error"}],
        ) from exc
    except AdapterError as exc:
        raise HTTPException(
            status_code=502,
            detail={"message": exc.message, "error_kind": exc.error_kind},
        ) from exc


@router.post("/{connector_id}/content/editor", response_model=EditorContent)
async def read_editor_content(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    connector_id: uuid.UUID,
    request: EditorContentRequest,
) -> Any:
    """Read bounded source text and the opaque version required to save it."""
    adapter, access = await resolve_adapter(
        session, connector_id, current_user, resources, requires="read"
    )
    if not isinstance(adapter, SupportsContentEdit):
        raise Problem(501, "connectors.no_content_editing", error_kind="config")
    try:
        result = await adapter.read_editor_content(request)
        if not at_least(access, "write"):
            return result.model_copy(
                update={
                    "writable": False,
                    "reason": say("You have read-only access to this connection"),
                }
            )
        return result
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=[{"loc": ["body"], "msg": str(exc), "type": "value_error"}],
        ) from exc
    except AdapterError as exc:
        raise HTTPException(
            status_code=502,
            detail={"message": exc.message, "error_kind": exc.error_kind},
        ) from exc


@router.patch("/{connector_id}/content/editor", response_model=ContentUpdated)
async def update_content(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    data_cache: DataCacheDep,
    names: NamesChangedDep,
    connector_id: uuid.UUID,
    request: UpdateContentRequest,
) -> Any:
    """Atomically replace editable content while its loaded version still matches."""
    adapter = await adapter_for(
        session, connector_id, current_user, resources, requires="write"
    )
    if not isinstance(adapter, SupportsContentEdit):
        raise Problem(501, "connectors.no_content_editing", error_kind="config")
    try:
        # A file written in place changes the text a connection may keep (D216).
        return await _invalidate_after(
            lambda: adapter.update_content(request),
            data_cache,
            connector_id,
            names=names,
            renames=True,
        )
    except ContentConflict:
        raise Problem(409, "connectors.file_changed") from None
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=[{"loc": ["body"], "msg": str(exc), "type": "value_error"}],
        ) from exc
    except AdapterError as exc:
        raise HTTPException(
            status_code=502,
            detail={"message": exc.message, "error_kind": exc.error_kind},
        ) from exc


@router.get("/{connector_id}/catalog", response_model=list[CatalogNode])
async def read_catalog(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    data_cache: DataCacheDep,
    response: Response,
    connector_id: uuid.UUID,
    node_id: str | None = None,
    refresh: bool = False,
) -> Any:
    """
    List the children of a catalog node, or the root when node_id is omitted.

    node_id is opaque: only the adapter that produced it knows how to read it.
    """
    source = await resolve_source(
        session, connector_id, current_user, resources, requires="read"
    )
    adapter = source.adapter
    if not isinstance(adapter, SupportsCatalog):
        # Browsing is an optional capability: a queue or a plain HTTP source
        # has no catalog to walk.
        raise Problem(501, "connectors.no_browsing", error_kind="config")
    try:
        return await cached_read(
            data_cache=data_cache,
            adapter=adapter,
            key=_cache_key(
                current_user, connector_id, "catalog", json.dumps(node_id)
            ),
            refresh=refresh,
            response=response,
            load=lambda: adapter.list_children(node_id),
            cache_format=CATALOG_CACHE_FORMAT,
            cache_ttl_seconds=source.cache_ttl_seconds,
        )
    except ValueError as exc:
        # 422: the node id names something this source may not or cannot
        # reach. That is the request being wrong, not the source failing.
        raise HTTPException(status_code=422, detail={"message": str(exc)}) from exc
    except AdapterError as exc:
        # 502: the request was valid, the upstream source failed. An empty list
        # would hide the difference between an empty node and a broken query.
        raise HTTPException(
            status_code=502,
            detail={"message": exc.message, "error_kind": exc.error_kind},
        )


@router.get("/{connector_id}/features", response_model=SourceFeatures)
async def read_source_features(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    response: Response,
    connector_id: uuid.UUID,
) -> Any:
    """Inspect optional features installed in this source now (D120)."""
    adapter = await adapter_for(
        session, connector_id, current_user, resources, requires="read"
    )
    if not isinstance(adapter, SupportsSourceFeatures):
        raise Problem(501, "connectors.no_runtime_features", error_kind="config")
    response.headers["Cache-Control"] = "no-store"
    try:
        observed = await adapter.source_features()
    except AdapterError as exc:
        raise HTTPException(
            status_code=502,
            detail={"message": exc.message, "error_kind": exc.error_kind},
        ) from exc
    # A profile is cached per adapter, so its words are English until here (D226).
    return observed.model_copy(
        update={
            "features": [
                feature.model_copy(
                    update={"title": say(feature.title), "reason": say_if(feature.reason)}
                )
                for feature in observed.features
            ]
        }
    )


@router.get("/{connector_id}/tunnel-targets", response_model=list[TunnelTarget])
async def read_tunnel_targets(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    response: Response,
    connector_id: uuid.UUID,
) -> Any:
    """Where a connection that carries others leads, offered as a form's host
    (D479). The owner's alone: only an owner's connection is a tunnel (D282)."""
    adapter = await adapter_for(
        session, connector_id, current_user, resources, requires="own"
    )
    if not isinstance(adapter, ListsTunnelTargets):
        raise Problem(501, "connectors.no_tunnel_targets", error_kind="config")
    response.headers["Cache-Control"] = "no-store"
    try:
        return await adapter.tunnel_targets()
    except AdapterError as exc:
        raise HTTPException(
            status_code=502,
            detail={"message": exc.message, "error_kind": exc.error_kind},
        ) from exc


@router.post(
    "/{connector_id}/downloads/page",
    response_class=FileResponse,
    responses={
        200: {
            "content": {
                "text/csv": {"schema": {"type": "string", "format": "binary"}},
                PARQUET_MEDIA_TYPE: {"schema": {"type": "string", "format": "binary"}},
            },
            "description": "The visible table page as CSV or Parquet",
        }
    },
)
async def download_page(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    connector_id: uuid.UUID,
    request: DownloadPageRequest,
) -> Response:
    """Re-read the bounded page the grid describes and hand it over.

    Nothing is left behind. Keeping a copy is the route below, asked for
    separately, because a download that also filed itself away was leaving
    litter in the personal storage of everyone who only wanted the file (D28).
    """
    result = await _page_for_download(
        session, current_user, resources, connector_id, request
    )
    try:
        body = await to_thread.run_sync(
            lambda: downloads.page_file(
                request.format, columns=request.columns, result=result
            )
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=[{"loc": ["body"], "msg": str(exc), "type": "value_error"}],
        ) from None
    filename = downloads.page_filename(request.title, file_format=request.format)
    return Response(
        content=body,
        media_type=downloads.MEDIA_TYPES[request.format],
        headers={
            "Cache-Control": "private, no-store",
            "Content-Disposition": content_tickets.content_disposition(
                filename, inline=False
            ),
        },
    )


@router.post(
    "/{connector_id}/downloads/page/keep",
    response_model=downloads.KeptDownload,
)
async def keep_page(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    connector_id: uuid.UUID,
    request: DownloadPageRequest,
) -> downloads.KeptDownload:
    """Write the same page into the caller's own files, and send nothing back."""
    result = await _page_for_download(
        session, current_user, resources, connector_id, request
    )
    try:
        path = await to_thread.run_sync(
            lambda: downloads.save_page(
                home=storage.home_dir(current_user.id),
                connector_id=connector_id,
                title=request.title,
                columns=request.columns,
                result=result,
                file_format=request.format,
            )
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=[{"loc": ["body"], "msg": str(exc), "type": "value_error"}],
        ) from None
    except OSError:
        raise Problem(507, "connectors.page_not_stored", error_kind="config") from None
    return downloads.KeptDownload(filename=path.name, row_count=len(result.rows))


async def _page_for_download(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    connector_id: uuid.UUID,
    request: DownloadPageRequest,
) -> FetchResult:
    """The fresh page both destinations are written from.

    Read again rather than taken from the client: the columns a stale layout
    names are checked against this answer, so nothing can shift a value under
    the wrong heading.
    """
    adapter = await adapter_for(
        session, connector_id, current_user, resources, requires="read"
    )
    if not isinstance(adapter, SupportsFetch):
        raise Problem(501, "connectors.no_reading_rows", error_kind="config")
    fetch_request = FetchRequest.model_validate(
        request.model_dump(exclude={"title", "columns", "format"})
    )
    try:
        return await adapter.fetch(fetch_request)
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=[{"loc": ["body"], "msg": str(exc), "type": "value_error"}],
        ) from None
    except AdapterError as exc:
        raise HTTPException(
            status_code=502,
            detail={"message": exc.message, "error_kind": exc.error_kind},
        ) from None


@router.post(
    "/{connector_id}/downloads/export",
    response_model=downloads.ExportReady,
)
async def export_all_rows(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    connector_id: uuid.UUID,
    request: downloads.ExportDownloadRequest,
) -> downloads.ExportReady:
    """Stage every matching row, outside personal storage, to be handed over.

    Staged rather than streamed into the answer because a native browser
    download is what keeps a whole relation out of the browser's memory, and
    a native download needs an address to point at (D28). The file lives in a
    directory of its own and goes when the ticket is redeemed, so nothing is
    kept by a download nobody asked to keep.
    """
    adapter = _exporting_adapter(
        await adapter_for(
            session, connector_id, current_user, resources, requires="read"
        )
    )
    export_request = ExportRequest.model_validate(
        request.model_dump(exclude={"title", "format"})
    )
    try:
        path, row_count = await downloads.stream_export(
            title=request.title,
            columns=await _export_columns(adapter, export_request, request.format),
            batches=adapter.export_rows(export_request),
            file_format=request.format,
        )
    except ExportCostQuestion as asked:
        raise _cost_question(asked) from None
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=[{"loc": ["body"], "msg": str(exc), "type": "value_error"}],
        ) from None
    except AdapterError as exc:
        raise HTTPException(
            status_code=502,
            detail={"message": exc.message, "error_kind": exc.error_kind},
        ) from None
    except OSError:
        raise Problem(507, "connectors.export_not_stored", error_kind="config") from None

    ticket = downloads.issue_export_ticket(
        user_id=current_user.id,
        connector_id=connector_id,
        filename=path.name,
        scratch=path.parent.name,
    )
    return downloads.ExportReady(
        filename=path.name,
        row_count=row_count,
        download_url=f"{settings.API_V1_STR}/connectors/export-downloads/{ticket}",
    )


@router.post(
    "/{connector_id}/downloads/export/keep",
    response_model=downloads.KeptDownload,
)
async def keep_all_rows(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    connector_id: uuid.UUID,
    request: downloads.ExportDownloadRequest,
) -> downloads.KeptDownload:
    """Write every matching row into the caller's own files, and send nothing back."""
    adapter = _exporting_adapter(
        await adapter_for(
            session, connector_id, current_user, resources, requires="read"
        )
    )
    export_request = ExportRequest.model_validate(
        request.model_dump(exclude={"title", "format"})
    )
    try:
        path, row_count = await downloads.save_export(
            home=storage.home_dir(current_user.id),
            connector_id=connector_id,
            title=request.title,
            columns=await _export_columns(adapter, export_request, request.format),
            batches=adapter.export_rows(export_request),
            file_format=request.format,
        )
    except ExportCostQuestion as asked:
        raise _cost_question(asked) from None
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=[{"loc": ["body"], "msg": str(exc), "type": "value_error"}],
        ) from None
    except AdapterError as exc:
        raise HTTPException(
            status_code=502,
            detail={"message": exc.message, "error_kind": exc.error_kind},
        ) from None
    except OSError:
        raise Problem(507, "connectors.export_not_stored", error_kind="config") from None
    return downloads.KeptDownload(filename=path.name, row_count=row_count)


def _cost_question(asked: ExportCostQuestion) -> HTTPException:
    """409: nothing was read; the client asks, and sends `spend_bytes` (D490)."""
    return HTTPException(
        status_code=409,
        detail={"message": asked.message, "error_kind": "cost", "spend_bytes": asked.bytes},
    )


async def _export_columns(
    adapter: SupportsExport, request: ExportRequest, file_format: TableFileFormat
) -> list[FileColumn]:
    """The exported columns with their types, asked of the source before any
    row is read: its relation model when it describes the node, otherwise one
    row's page of the same node (D547). A CSV types nothing, so asks nothing."""
    types: dict[str, ColumnType] = {}
    if file_format == "parquet":
        types = await _described_types(adapter, request.node_id)
        if not types and isinstance(adapter, SupportsFetch):
            page = await adapter.fetch(
                FetchRequest(node_id=request.node_id, limit=1, spend_bytes=request.spend_bytes)
            )
            types = {column.name: column.type for column in page.columns}
    return downloads.typed_columns(request.columns, types)


async def _described_types(adapter: object, node_id: str) -> dict[str, ColumnType]:
    if not isinstance(adapter, SupportsRelationModel):
        return {}
    try:
        model = await adapter.relation_model(node_id)
    except (NodeNotFound, ValueError, AdapterError):
        return {}
    return {column.name: column.type for column in model.columns}


def _exporting_adapter(adapter: object) -> SupportsExport:
    if not isinstance(adapter, SupportsExport):
        raise Problem(501, "connectors.no_export_all", error_kind="config")
    return adapter


@router.post("/{connector_id}/documents", response_model=DocumentsPage)
async def read_documents(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    connector_id: uuid.UUID,
    request: DocumentsRequest,
) -> Any:
    """
    Read a page of whole documents under the grid's own filters and order (D295).

    Not cached: a page here is opened to be edited, and an edit must start from
    the document as it is. Asked for `cards`, each document also arrives drawn
    as a view (D525).
    """
    source = await resolve_source(
        session, connector_id, current_user, resources, requires="read"
    )
    adapter, access = source.adapter, source.access
    if not isinstance(adapter, SupportsDocuments):
        raise Problem(501, "connectors.no_reading_rows", error_kind="config")
    try:
        page = await adapter.read_documents(request)
    except NodeNotFound as exc:
        raise HTTPException(status_code=404, detail={"message": str(exc)}) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=[{"loc": ["body"], "msg": str(exc), "type": "value_error"}],
        ) from exc
    except AdapterError as exc:
        raise HTTPException(
            status_code=502,
            detail={"message": exc.message, "error_kind": exc.error_kind},
        ) from exc
    if request.cards:
        # Built here, after the source answered, so no source has code for
        # them (D525).
        page = page.model_copy(update={"items": cards(page.items, page.notation)})
    if not at_least(access, "write"):
        read_only = say("You have read-only access to this connection")
        return page.model_copy(
            update={
                "change_supported": False,
                "change_reason": read_only,
                "insert_supported": False,
                "insert_reason": read_only,
            }
        )
    return page


@router.post("/{connector_id}/documents/new", response_model=DocumentInserted)
async def insert_document(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    data_cache: DataCacheDep,
    connector_id: uuid.UUID,
    request: DocumentInsertRequest,
) -> Any:
    """Add one document written as text, a cloned one included (D459)."""
    adapter = await adapter_for(
        session, connector_id, current_user, resources, requires="write"
    )
    if not isinstance(adapter, SupportsDocuments):
        raise Problem(501, "connectors.no_row_editing", error_kind="config")
    try:
        return await _invalidate_after(
            lambda: adapter.insert_document(request), data_cache, connector_id
        )
    except NodeNotFound as exc:
        raise HTTPException(status_code=404, detail={"message": str(exc)}) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=[{"loc": ["body"], "msg": str(exc), "type": "value_error"}],
        ) from exc
    except AdapterError as exc:
        raise HTTPException(
            status_code=502,
            detail={"message": exc.message, "error_kind": exc.error_kind},
        ) from exc


@router.patch("/{connector_id}/documents", response_model=DocumentChanged)
async def change_document(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    data_cache: DataCacheDep,
    connector_id: uuid.UUID,
    request: DocumentChangeRequest,
) -> Any:
    """Change the fields of one document that differ, if it is still the one read (D295)."""
    adapter = await adapter_for(
        session, connector_id, current_user, resources, requires="write"
    )
    if not isinstance(adapter, SupportsDocuments):
        raise Problem(501, "connectors.no_row_editing", error_kind="config")
    try:
        return await _invalidate_after(
            lambda: adapter.change_document(request), data_cache, connector_id
        )
    except RowConflict:
        raise Problem(409, "connectors.row_changed") from None
    except NodeNotFound as exc:
        raise HTTPException(status_code=404, detail={"message": str(exc)}) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=[{"loc": ["body"], "msg": str(exc), "type": "value_error"}],
        ) from exc
    except AdapterError as exc:
        raise HTTPException(
            status_code=502,
            detail={"message": exc.message, "error_kind": exc.error_kind},
        ) from exc


@router.patch("/{connector_id}/rows/cell", response_model=UpdateCellResult)
async def update_cell(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    data_cache: DataCacheDep,
    connector_id: uuid.UUID,
    request: UpdateCellRequest,
) -> Any:
    """Change one cell if the fetched row version is still current."""
    adapter = await adapter_for(
        session, connector_id, current_user, resources, requires="write"
    )
    if not isinstance(adapter, SupportsUpdate):
        raise Problem(501, "connectors.no_row_editing", error_kind="config")
    try:
        return await _invalidate_after(
            lambda: adapter.update_cell(request), data_cache, connector_id
        )
    except RowConflict:
        raise Problem(409, "connectors.row_changed") from None
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=[{"loc": ["body"], "msg": str(exc), "type": "value_error"}],
        ) from exc
    except AdapterError as exc:
        raise HTTPException(
            status_code=502,
            detail={"message": exc.message, "error_kind": exc.error_kind},
        ) from exc


@router.patch("/{connector_id}/rows/cells", response_model=UpdateCellsResult)
async def update_cells(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    data_cache: DataCacheDep,
    connector_id: uuid.UUID,
    request: UpdateCellsRequest,
) -> Any:
    """
    Change a block of cells across several rows, or none of them.

    Values the column's type cannot read are an answer naming every such cell,
    with nothing written; a row that no longer holds the version it was read
    with is the same conflict a single-cell edit gives.
    """
    adapter = await adapter_for(
        session, connector_id, current_user, resources, requires="write"
    )
    if not isinstance(adapter, SupportsUpdate):
        raise Problem(501, "connectors.no_row_changes", error_kind="config")
    try:
        result = await adapter.update_cells(request)
    except RowConflict:
        raise Problem(409, "connectors.rows_changed") from None
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=[{"loc": ["body"], "msg": str(exc), "type": "value_error"}],
        ) from exc
    except AdapterError as exc:
        raise HTTPException(
            status_code=502,
            detail={"message": exc.message, "error_kind": exc.error_kind},
        ) from exc
    if isinstance(result, CellsUpdated):
        await data_cache.invalidate_connector(connector_id)
    return result


@router.post("/{connector_id}/rows", response_model=InsertRowResult)
async def insert_row(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    data_cache: DataCacheDep,
    connector_id: uuid.UUID,
    request: InsertRowRequest,
) -> Any:
    """Insert one row, preserving defaults for columns the caller omitted."""
    adapter = await adapter_for(
        session, connector_id, current_user, resources, requires="write"
    )
    if not isinstance(adapter, SupportsInsert):
        raise Problem(501, "connectors.no_row_inserts", error_kind="config")
    try:
        return await _invalidate_after(
            lambda: adapter.insert_row(request), data_cache, connector_id
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=[{"loc": ["body"], "msg": str(exc), "type": "value_error"}],
        ) from exc
    except AdapterError as exc:
        raise HTTPException(
            status_code=502,
            detail={"message": exc.message, "error_kind": exc.error_kind},
        ) from exc


@router.delete("/{connector_id}/rows", response_model=DeleteRowsResult)
async def delete_rows(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    data_cache: DataCacheDep,
    connector_id: uuid.UUID,
    request: DeleteRowsRequest,
) -> Any:
    """Delete versioned rows only when every selected row is still current."""
    adapter = await adapter_for(
        session, connector_id, current_user, resources, requires="write"
    )
    if not isinstance(adapter, SupportsDelete):
        raise Problem(501, "connectors.no_row_deletes", error_kind="config")
    try:
        return await _invalidate_after(
            lambda: adapter.delete_rows(request), data_cache, connector_id
        )
    except RowConflict:
        raise Problem(409, "connectors.rows_changed") from None
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=[{"loc": ["body"], "msg": str(exc), "type": "value_error"}],
        ) from exc
    except AdapterError as exc:
        raise HTTPException(
            status_code=502,
            detail={"message": exc.message, "error_kind": exc.error_kind},
        ) from exc


@router.patch("/{connector_id}/rows/move", response_model=MoveRowsResult)
async def move_rows(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    data_cache: DataCacheDep,
    connector_id: uuid.UUID,
    request: MoveRowsRequest,
) -> Any:
    """Put versioned rows at one position, only while every handle is current."""
    adapter = await adapter_for(
        session, connector_id, current_user, resources, requires="write"
    )
    if not isinstance(adapter, SupportsMoveRows):
        raise Problem(501, "connectors.no_row_moves", error_kind="config")
    try:
        return await _invalidate_after(
            lambda: adapter.move_rows(request), data_cache, connector_id
        )
    except RowConflict:
        raise Problem(409, "connectors.rows_changed") from None
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=[{"loc": ["body"], "msg": str(exc), "type": "value_error"}],
        ) from exc
    except AdapterError as exc:
        raise HTTPException(
            status_code=502,
            detail={"message": exc.message, "error_kind": exc.error_kind},
        ) from exc


async def import_sides(
    session: SessionDep,
    connector_id: uuid.UUID,
    request: imports.ImportRowsRequest,
    current_user: CurrentUser,
    resources: ResourcesDep,
) -> tuple[DataAdapter, SupportsFetch]:
    """The two connectors this command names, each with its own permission.

    Writing into the target and reading the source are separate grants (D33),
    and neither implies the other.
    """
    try:
        source_id = uuid.UUID(request.source_connector_id)
    except ValueError:
        raise HTTPException(
            status_code=422,
            detail=[
                {
                    "loc": ["body", "source_connector_id"],
                    "msg": say("That is not a connector id"),
                    "type": "value_error",
                }
            ],
        ) from None
    target = await adapter_for(
        session, connector_id, current_user, resources, requires="write"
    )
    source = await adapter_for(
        session, source_id, current_user, resources, requires="read"
    )
    if not isinstance(source, SupportsFetch):
        raise Problem(501, "connectors.source_not_rows", error_kind="config")
    return target, source


async def _read_for_import(
    source: SupportsFetch,
    request: imports.ImportRowsRequest | imports.CreateRelationFromSourceRequest,
    ceiling: int,
) -> imports.ReadRows:
    try:
        pairs = (
            request.columns
            if isinstance(request, imports.ImportRowsRequest)
            else request.pairs()
        )
        return await imports.read_rows(source, request.source_node_id, pairs, ceiling)
    except NodeNotFound as exc:
        raise HTTPException(status_code=404, detail={"message": str(exc)}) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=[{"loc": ["body"], "msg": str(exc), "type": "value_error"}],
        ) from exc
    except AdapterError as exc:
        raise HTTPException(
            status_code=502,
            detail={"message": exc.message, "error_kind": exc.error_kind},
        ) from exc


@router.post("/{connector_id}/import/preview", response_model=imports.ImportPreview)
async def preview_import(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    connector_id: uuid.UUID,
    request: imports.ImportRowsRequest,
) -> Any:
    """
    The first rows as they would arrive, through the pairing that was given.

    It answers "have I paired these columns correctly", and deliberately says
    nothing about the target: the move itself checks every value and writes
    nothing when one cannot be read, so a second validating call would be the
    same answer one step earlier and a second contract to keep in step.
    """
    _, source = await import_sides(
        session, connector_id, request, current_user, resources
    )
    read = await _read_for_import(source, request, imports.PREVIEW_ROWS)
    return imports.ImportPreview(
        columns=read.columns, rows=read.rows, more=read.truncated
    )


class RowCommandRequest(BaseModel):
    """One command, the relation it belongs to, and the rows it is about.

    The keys are the values of the column the command declared as its own
    `identified_by`. They are the source's to read: nothing here knows what a
    process id is, and a key that means nothing to the source is refused by it
    rather than validated by a rule restated in this module.
    """

    node_id: str
    name: str
    keys: Annotated[list[str], Field(min_length=1, max_length=500)]


@router.post("/{connector_id}/rows/command", response_model=RowCommandResult)
async def run_row_command(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    data_cache: DataCacheDep,
    connector_id: uuid.UUID,
    body: RowCommandRequest,
) -> Any:
    """
    Do one source-declared thing to the rows somebody selected.

    The command is resolved through what the node offers, so what a client is
    shown and what the server allows cannot drift apart — and the level it
    needs is the command's own statement, checked after the name has resolved
    for the reason an action's is (D70).
    """
    adapter, access = await resolve_adapter(
        session, connector_id, current_user, resources, requires="read"
    )
    if not isinstance(adapter, SupportsRowCommands):
        raise Problem(501, "connectors.no_row_commands", error_kind="config")
    offered = {
        command.name: command for command in adapter.row_commands(body.node_id)
    }
    command = offered.get(body.name)
    if command is None:
        raise Problem(404, "actions.unknown_row_command", name=body.name)
    if not at_least(access, command.requires):
        raise Problem(403, ACTION_NEEDS[command.requires], action=say(command.title))
    try:
        result = await adapter.run_row_command(body.node_id, body.name, body.keys)
    except UnknownRowCommand as exc:
        raise HTTPException(
            status_code=404, detail={"message": str(exc)}
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"message": str(exc)}) from exc
    except AdapterError as exc:
        raise HTTPException(
            status_code=502,
            detail={"message": exc.message, "error_kind": exc.error_kind},
        ) from exc
    # What the command did is not in the page that was read a moment ago.
    await data_cache.invalidate_connector(connector_id)
    return result


class PickedRowsRequest(BaseModel):
    """The relation the rows were picked in, the action offered there, and the rows."""

    node_id: str
    action: str
    keys: Annotated[
        list[Annotated[list[str], Field(min_length=1, max_length=4)]],
        Field(min_length=1, max_length=500),
    ]


@router.post("/{connector_id}/rows/picked", response_model=PickedRowsTarget)
async def resolve_picked_rows(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    connector_id: uuid.UUID,
    body: PickedRowsRequest,
) -> Any:
    """
    The node and the parameters of an action over rows somebody picked (D209).

    Nothing is done here: the answer opens the action's own window, whose
    preview, review and run check everything again.
    """
    adapter, access = await resolve_adapter(
        session, connector_id, current_user, resources, requires="read"
    )
    if not isinstance(adapter, SupportsPickedRows):
        raise Problem(501, "connectors.no_picked_row_actions", error_kind="config")
    offered = {
        item.action: item for item in adapter.picked_rows_actions(body.node_id)
    }
    found = offered.get(body.action)
    if found is None:
        raise Problem(404, "actions.not_offered", name=body.action)
    if not at_least(access, found.requires):
        raise Problem(403, ACTION_NEEDS[found.requires], action=say(found.title))
    return await perform(
        lambda: adapter.resolve_picked_rows(body.node_id, body.action, body.keys)
    )


@router.post("/{connector_id}/relations/options", response_model=NewRelationOptions)
async def new_relation_options(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    connector_id: uuid.UUID,
    request: imports.NewRelationTarget,
) -> Any:
    """What one source-owned container accepts for a new relation."""
    target = await adapter_for(
        session, connector_id, current_user, resources, requires="structure"
    )
    if not isinstance(target, SupportsCreateRelation):
        raise Problem(501, "connectors.no_relation_create", error_kind="config")
    return await shape_change(
        lambda: target.new_relation_options(request.parent_node_id)
    )


def _in_connection(target: ReferenceTarget, connector: Connector) -> ReferenceTarget:
    """Say which connection the rows are in, which the source cannot (D108).

    An adapter knows itself and not its own identity, so it answers with a node
    and a predicate; this is the one place that knows which connection was
    asked. A declared reference has already named its own, and that one stands.
    """
    if not isinstance(target, ReferencedRows) or target.connector is not None:
        return target
    return target.model_copy(
        update={
            "connector": ReferenceConnection(
                id=connector.id,
                name=connector.name,
                adapter_type=connector.adapter_type,
            )
        }
    )


@router.post("/{connector_id}/references", response_model=ReferenceTarget)
async def follow_reference(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    connector_id: uuid.UUID,
    request: FollowReferenceRequest,
) -> Any:
    """
    Follow one foreign key of one row to the rows it names.

    The answer carries the target node as the catalog describes it and the
    predicate the source built against that target's own columns. Reading is
    enough: following a key looks at rows the caller may already read.
    """
    # Through the one door to a live source, declared reference or not: that is
    # where a switched-off connection is refused, and a route that reached past
    # it would be the exception that unlearns the rule.
    adapter = await adapter_for(
        session, connector_id, current_user, resources, requires="read"
    )
    connector = await get_or_404(session, connector_id, current_user, requires="read")
    try:
        # A name this application issued is answered by this application: the
        # source has never heard of it, and a file source has no references at
        # all yet still has the ones somebody drew (D107).
        if declared.parse_name(request.reference) is not None:
            return _in_connection(
                await declared.follow(
                    session,
                    user=current_user,
                    resources=resources,
                    connector_id=connector_id,
                    request=request,
                ),
                connector,
            )
        if not isinstance(adapter, SupportsReferences):
            raise Problem(501, "connectors.no_references", error_kind="config")
        if request.direction == "incoming" and not isinstance(
            adapter, SupportsArrivingReferences
        ):
            raise Problem(501, "connectors.no_referrers", error_kind="config")
        return _in_connection(await adapter.follow_reference(request), connector)
    except NodeNotFound as exc:
        raise HTTPException(status_code=404, detail={"message": str(exc)}) from exc
    except ValueError as exc:
        # The reference or its columns, checked against what the source says
        # now. A bad request rather than an upstream failure: nothing was run.
        raise HTTPException(
            status_code=422,
            detail=[{"loc": ["body"], "msg": str(exc), "type": "value_error"}],
        ) from exc
    except AdapterError as exc:
        raise HTTPException(
            status_code=502,
            detail={"message": exc.message, "error_kind": exc.error_kind},
        ) from exc


@router.post(
    "/{connector_id}/references/arriving", response_model=list[ArrivingReference]
)
async def arriving_references(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    connector_id: uuid.UUID,
    request: ArrivingReferencesRequest,
) -> Any:
    """
    List the keys of other relations that land on this one (D110).

    Asked when somebody wants the way back, not on every page: this is a
    search of the catalog for arriving keys rather than a reading of one
    relation's own definition. Following one is the ordinary follow route with
    `direction="incoming"`, so nothing here says where anything is.
    """
    adapter = await adapter_for(
        session, connector_id, current_user, resources, requires="read"
    )
    if not isinstance(adapter, SupportsArrivingReferences):
        raise Problem(501, "connectors.no_referrers", error_kind="config")
    try:
        return await adapter.arriving_references(request.node_id)
    except NodeNotFound as exc:
        raise HTTPException(status_code=404, detail={"message": str(exc)}) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=[{"loc": ["body"], "msg": str(exc), "type": "value_error"}],
        ) from exc
    except AdapterError as exc:
        raise HTTPException(
            status_code=502,
            detail={"message": exc.message, "error_kind": exc.error_kind},
        ) from exc


@router.get("/{connector_id}/relation-model", response_model=RelationModel)
async def read_relation_model(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    data_cache: DataCacheDep,
    connector_id: uuid.UUID,
    node_id: str,
    response: Response,
    refresh: bool = Query(default=False),
) -> Any:
    """Describe one relation named by its opaque catalog node id."""
    adapter, access = await resolve_adapter(
        session, connector_id, current_user, resources, requires="read"
    )
    if not isinstance(adapter, SupportsRelationModel):
        raise Problem(501, "connectors.no_relation_description", error_kind="config")
    try:
        model = await cached_read(
            data_cache=data_cache,
            adapter=adapter,
            key=_cache_key(
                current_user, connector_id, "relation", json.dumps(node_id)
            ),
            refresh=refresh,
            response=response,
            load=lambda: adapter.relation_model(node_id),
            cache_format=RELATION_MODEL_CACHE_FORMAT,
        )
        if not at_least(access, "structure"):
            return without_structure_changes(
                model, say("You may not change the structure of this connection")
            )
        return model
    except NodeNotFound as exc:
        raise HTTPException(status_code=404, detail={"message": str(exc)}) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=[
                {
                    "loc": ["query", "node_id"],
                    "msg": str(exc),
                    "type": "value_error",
                }
            ],
        ) from exc
    except AdapterError as exc:
        raise HTTPException(
            status_code=502,
            detail={"message": exc.message, "error_kind": exc.error_kind},
        ) from exc


@router.post("/{connector_id}/relation-models", response_model=RelationModelsResult)
async def read_relation_models(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    data_cache: DataCacheDep,
    connector_id: uuid.UUID,
    request: RelationModelsRequest,
    response: Response,
    refresh: bool = Query(default=False),
) -> RelationModelsResult:
    """Describe a bounded set of relations for graph and structure reuse."""
    adapter, access = await resolve_adapter(
        session, connector_id, current_user, resources, requires="read"
    )
    if not isinstance(adapter, SupportsRelationModel):
        raise Problem(501, "connectors.no_relation_description", error_kind="config")
    request = RelationModelsRequest(node_ids=sorted(request.node_ids))
    cache_request = json.dumps(request.node_ids, ensure_ascii=False)

    async def load() -> RelationModelsResult:
        result = await _relation_models_for_request(adapter, request)
        if result.failures:
            raise _IncompleteRelationModels(result)
        return result

    try:
        try:
            result = await cached_read(
                data_cache=data_cache,
                adapter=adapter,
                key=_cache_key(current_user, connector_id, "relation", cache_request),
                refresh=refresh,
                response=response,
                load=load,
                cache_format=RELATION_MODELS_CACHE_FORMAT,
            )
        except _IncompleteRelationModels as exc:
            result = exc.result
            data_cache.observe("bypass")
            response.headers["X-Data-Cache"] = "bypass"
            response.headers["X-Data-Cache-Age"] = "0.000"
        if at_least(access, "structure"):
            return result
        reason = say("You may not change the structure of this connection")
        return result.model_copy(
            update={
                "models": [
                    without_structure_changes(model, reason) for model in result.models
                ]
            }
        )
    except AdapterError as exc:
        raise HTTPException(
            status_code=502,
            detail={"message": exc.message, "error_kind": exc.error_kind},
        ) from exc


@asynccontextmanager
async def _until_gone(request: Request) -> AsyncIterator[Callable[[], bool]]:
    """A stop check that turns true once the caller has gone or the route ends.

    A client going away does not cancel the handler, and a walk on a worker
    thread cannot be cancelled anyway: it is asked to stop between entries.
    Only for a route that reads no body: what it receives after the empty one
    a GET carries is the disconnect.
    """
    gone = threading.Event()

    async def watch() -> None:
        while (await request.receive())["type"] != "http.disconnect":
            pass
        gone.set()

    watcher = asyncio.create_task(watch())
    try:
        yield gone.is_set
    finally:
        gone.set()
        watcher.cancel()


@router.get("/{connector_id}/catalog/search", response_model=NodeSearchResult)
async def search_catalog(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    request: Request,
    connector_id: uuid.UUID,
    # Bounded by the route as well as by the model, from the same numbers: a
    # query string is validated before a handler runs, and that is where a
    # caller's mistake should be answered.
    query: str = Query(min_length=1, max_length=MAX_QUERY_LENGTH),
    node_id: str | None = None,
    limit: int = Query(default=DEFAULT_MATCHES, ge=1, le=MAX_MATCHES),
) -> Any:
    """Find nodes by name below one level of the catalog.

    A read of the catalog and nothing more: what comes back are the same nodes
    the listing gives, each with the place it was found in (D76). Every word
    must be in a name and nothing is compiled (D202); the walk's ceilings are
    the source's, its clock is a costly cell's in the search, and it stops when
    the caller has gone (D200). A tree's matches carry their ancestors, which
    is how it places them without a node path (D91).
    """
    adapter = await adapter_for(
        session, connector_id, current_user, resources, requires="read"
    )
    if not isinstance(adapter, SupportsNodeSearch) or not searches_its_catalog(
        type(adapter)
    ):
        raise Problem(501, "connectors.no_search", error_kind="config")
    try:
        async with _until_gone(request) as gone:
            return await adapter.search_nodes(
                NodeSearchRequest(node_id=node_id, query=query, limit=limit),
                SearchBounds(
                    deadline=time.monotonic() + settings.SEARCH_COSTLY_SECONDS,
                    stopped=gone,
                ),
            )
    except NodeNotFound as exc:
        raise HTTPException(status_code=404, detail={"message": str(exc)}) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=[
                {
                    "loc": ["query", "query"],
                    "msg": str(exc),
                    "type": "value_error",
                }
            ],
        ) from exc
    except AdapterError as exc:
        raise HTTPException(
            status_code=502,
            detail={"message": exc.message, "error_kind": exc.error_kind},
        ) from exc


@router.get(
    "/{connector_id}/catalog/search-contents", response_model=NodeSearchResult
)
async def search_catalog_contents(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    connector_id: uuid.UUID,
    query: str = Query(min_length=1, max_length=MAX_QUERY_LENGTH),
    node_id: str | None = None,
    limit: int = Query(default=DEFAULT_MATCHES, ge=1, le=MAX_MATCHES),
) -> Any:
    """Find nodes whose contents hold the words, below one level.

    A separate route from the one above because it is a separate promise: this
    one opens files, and a source that lists names without being able to read
    them answers 501 here and is never offered the gesture (D76). Bounded by
    what it may read rather than by a clock: it is the gesture whose price was
    stated before it started.
    """
    adapter = await adapter_for(
        session, connector_id, current_user, resources, requires="read"
    )
    if not isinstance(adapter, SearchesContents):
        raise Problem(501, "connectors.no_file_search", error_kind="config")
    try:
        return await adapter.search_contents(
            NodeSearchRequest(node_id=node_id, query=query, limit=limit)
        )
    except NodeNotFound as exc:
        raise HTTPException(status_code=404, detail={"message": str(exc)}) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=[
                {
                    "loc": ["query", "query"],
                    "msg": str(exc),
                    "type": "value_error",
                }
            ],
        ) from exc
    except AdapterError as exc:
        raise HTTPException(
            status_code=502,
            detail={"message": exc.message, "error_kind": exc.error_kind},
        ) from exc


@router.get("/{connector_id}/node-summary", response_model=NodeSummary)
async def read_node_summary(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    connector_id: uuid.UUID,
    node_id: str,
) -> Any:
    """Describe one node itself: its facts, and what its format states.

    Reading is enough, and nothing here depends on the grant beyond it: a
    summary says what a node is, and everything in it is already visible to
    somebody who may list the level it sits in (D75).
    """
    adapter = await adapter_for(
        session, connector_id, current_user, resources, requires="read"
    )
    if not isinstance(adapter, SupportsNodeSummary):
        raise Problem(501, "connectors.no_node_description", error_kind="config")
    try:
        return await adapter.node_summary(node_id)
    except NodeNotFound as exc:
        raise HTTPException(status_code=404, detail={"message": str(exc)}) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=[
                {
                    "loc": ["query", "node_id"],
                    "msg": str(exc),
                    "type": "value_error",
                }
            ],
        ) from exc
    except AdapterError as exc:
        raise HTTPException(
            status_code=502,
            detail={"message": exc.message, "error_kind": exc.error_kind},
        ) from exc


async def _change_column(
    run: Callable[[], Awaitable[ColumnChangeResult]],
) -> ColumnChangeResult:
    try:
        return await run()
    except NodeNotFound as exc:
        raise HTTPException(status_code=404, detail={"message": str(exc)}) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=[{"loc": ["body"], "msg": str(exc), "type": "value_error"}],
        ) from exc
    except AdapterError as exc:
        raise HTTPException(
            status_code=502,
            detail={"message": exc.message, "error_kind": exc.error_kind},
        ) from exc


@router.post("/{connector_id}/columns", response_model=ColumnChangeResult)
async def add_column(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    data_cache: DataCacheDep,
    connector_id: uuid.UUID,
    request: AddColumnRequest,
) -> ColumnChangeResult:
    """Add one validated column to a relation."""
    adapter = await adapter_for(
        session, connector_id, current_user, resources, requires="structure"
    )
    if not isinstance(adapter, SupportsAddColumn):
        raise Problem(501, "connectors.no_add_column", error_kind="config")
    return await _invalidate_after(
        lambda: _change_column(lambda: adapter.add_column(request)),
        data_cache,
        connector_id,
    )


@router.delete("/{connector_id}/columns", response_model=ColumnChangeResult)
async def drop_column(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    data_cache: DataCacheDep,
    connector_id: uuid.UUID,
    request: DropColumnRequest,
) -> ColumnChangeResult:
    """Drop one exact column after the caller's explicit confirmation."""
    adapter = await adapter_for(
        session, connector_id, current_user, resources, requires="structure"
    )
    if not isinstance(adapter, SupportsDropColumn):
        raise Problem(501, "connectors.no_drop_column", error_kind="config")
    return await _invalidate_after(
        lambda: _change_column(lambda: adapter.drop_column(request)),
        data_cache,
        connector_id,
    )


@router.patch("/{connector_id}/columns", response_model=ColumnChangeResult)
async def rename_column(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    data_cache: DataCacheDep,
    connector_id: uuid.UUID,
    request: RenameColumnRequest,
) -> ColumnChangeResult:
    """Rename one exact column without recreating it or its data."""
    adapter = await adapter_for(
        session, connector_id, current_user, resources, requires="structure"
    )
    if not isinstance(adapter, SupportsRenameColumn):
        raise Problem(501, "connectors.no_rename_column", error_kind="config")
    return await _invalidate_after(
        lambda: _change_column(lambda: adapter.rename_column(request)),
        data_cache,
        connector_id,
    )


@router.patch("/{connector_id}/columns/move", response_model=ColumnChangeResult)
async def move_column(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    data_cache: DataCacheDep,
    connector_id: uuid.UUID,
    request: MoveColumnRequest,
) -> ColumnChangeResult:
    """Move one exact column to a position among the relation's columns."""
    adapter = await adapter_for(
        session, connector_id, current_user, resources, requires="structure"
    )
    if not isinstance(adapter, SupportsMoveColumn):
        raise Problem(501, "connectors.no_move_column", error_kind="config")
    try:
        return await _invalidate_after(
            lambda: _change_column(lambda: adapter.move_column(request)),
            data_cache,
            connector_id,
        )
    except RowConflict:
        raise Problem(409, "connectors.rows_changed") from None


@router.patch("/{connector_id}/columns/default", response_model=ColumnChangeResult)
async def change_column_default(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    data_cache: DataCacheDep,
    connector_id: uuid.UUID,
    request: ColumnDefaultRequest,
) -> ColumnChangeResult:
    """Set one literal column default, or remove its current default."""
    adapter = await adapter_for(
        session, connector_id, current_user, resources, requires="structure"
    )
    if not isinstance(adapter, SupportsColumnDefault):
        raise Problem(501, "connectors.no_column_default", error_kind="config")
    return await _invalidate_after(
        lambda: _change_column(lambda: adapter.change_column_default(request)),
        data_cache,
        connector_id,
    )


async def _change_column_nullability(
    adapter: SupportsColumnNullability, request: ColumnNullabilityRequest
) -> ColumnNullabilityResult:
    try:
        return await adapter.change_column_nullability(request)
    except NodeNotFound as exc:
        raise HTTPException(status_code=404, detail={"message": str(exc)}) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=[{"loc": ["body"], "msg": str(exc), "type": "value_error"}],
        ) from exc
    except AdapterError as exc:
        raise HTTPException(
            status_code=502,
            detail={"message": exc.message, "error_kind": exc.error_kind},
        ) from exc


@router.patch(
    "/{connector_id}/columns/nullability", response_model=ColumnNullabilityResult
)
async def change_column_nullability(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    data_cache: DataCacheDep,
    connector_id: uuid.UUID,
    request: ColumnNullabilityRequest,
) -> Any:
    """
    Require a value in one column, or stop requiring one.

    Rows that already contradict the constraint are an answer rather than a
    failure: the source counts them and says how many, having changed nothing.
    Only a change invalidates what the connector cached.
    """
    adapter = await adapter_for(
        session, connector_id, current_user, resources, requires="structure"
    )
    if not isinstance(adapter, SupportsColumnNullability):
        raise Problem(501, "connectors.no_column_nullability", error_kind="config")
    result = await _change_column_nullability(adapter, request)
    if isinstance(result, NullabilityChanged):
        await data_cache.invalidate_connector(connector_id)
    return result


async def _change_column_type(
    adapter: SupportsColumnType, request: ColumnTypeRequest
) -> ColumnTypeChangeResult:
    try:
        return await adapter.change_column_type(request)
    except NodeNotFound as exc:
        raise HTTPException(status_code=404, detail={"message": str(exc)}) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=[{"loc": ["body"], "msg": str(exc), "type": "value_error"}],
        ) from exc
    except AdapterError as exc:
        raise HTTPException(
            status_code=502,
            detail={"message": exc.message, "error_kind": exc.error_kind},
        ) from exc


@router.patch("/{connector_id}/columns/type", response_model=ColumnTypeChangeResult)
async def change_column_type(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    data_cache: DataCacheDep,
    connector_id: uuid.UUID,
    request: ColumnTypeRequest,
) -> Any:
    """
    Give one column another type from the source's published list.

    The conversion is written by the source; there is no field a cast is read
    from. Rows the new type cannot read are an answer with a count where the
    source can produce one, and only a change invalidates what it cached.
    """
    adapter = await adapter_for(
        session, connector_id, current_user, resources, requires="structure"
    )
    if not isinstance(adapter, SupportsColumnType):
        raise Problem(501, "connectors.no_column_type", error_kind="config")
    result = await _change_column_type(adapter, request)
    if isinstance(result, ColumnTypeChanged):
        await data_cache.invalidate_connector(connector_id)
    return result


async def shape_change[T](adapter_call: Callable[[], Awaitable[T]]) -> T:
    """One reading of what an adapter can say about changing a shape."""
    try:
        return await adapter_call()
    except NodeNotFound as exc:
        raise HTTPException(status_code=404, detail={"message": str(exc)}) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=[{"loc": ["body"], "msg": str(exc), "type": "value_error"}],
        ) from exc
    except AdapterError as exc:
        raise HTTPException(
            status_code=502,
            detail={"message": exc.message, "error_kind": exc.error_kind},
        ) from exc


async def _indexing_adapter(
    session: SessionDep,
    connector_id: uuid.UUID,
    current_user: CurrentUser,
    resources: ResourcesDep,
) -> SupportsIndexes:
    adapter = await adapter_for(
        session, connector_id, current_user, resources, requires="structure"
    )
    if not isinstance(adapter, SupportsIndexes):
        raise Problem(501, "connectors.no_indexes", error_kind="config")
    return adapter


@router.post("/{connector_id}/indexes", response_model=CreateIndexResult)
async def create_index(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    data_cache: DataCacheDep,
    connector_id: uuid.UUID,
    request: CreateIndexRequest,
) -> Any:
    """
    Index the named columns of one relation, in the order they are given.

    The source names the index; the request carries no name and no expression.
    Rows that already repeat under a unique index are an answer with a count,
    and only a created index invalidates what the connector cached.
    """
    adapter = await _indexing_adapter(session, connector_id, current_user, resources)
    result = await shape_change(lambda: adapter.create_index(request))
    if isinstance(result, IndexCreated):
        await data_cache.invalidate_connector(connector_id)
    return result


@router.delete("/{connector_id}/indexes", response_model=IndexDropped)
async def drop_index(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    data_cache: DataCacheDep,
    connector_id: uuid.UUID,
    request: DropIndexRequest,
) -> IndexDropped:
    """Drop one index of a relation, without an implicit cascade."""
    adapter = await _indexing_adapter(session, connector_id, current_user, resources)
    return await _invalidate_after(
        lambda: shape_change(lambda: adapter.drop_index(request)),
        data_cache,
        connector_id,
    )


async def _designing_adapter(
    session: SessionDep,
    connector_id: uuid.UUID,
    current_user: CurrentUser,
    resources: ResourcesDep,
) -> SupportsTableDesign:
    adapter = await adapter_for(
        session, connector_id, current_user, resources, requires="structure"
    )
    if not isinstance(adapter, SupportsTableDesign):
        raise Problem(501, "connectors.no_table_design", error_kind="config")
    return adapter


@router.post("/{connector_id}/table-design/options", response_model=TableDesignOptions)
async def table_design_options(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    connector_id: uuid.UUID,
    request: TableDesignTarget,
) -> Any:
    """
    What one destination will accept a designed table with.

    The vocabulary of types, index methods, functions and operator classes,
    read from this server rather than written down by the editor: which of them
    exist depends on the version and on what is installed, and a table kept in
    the browser would be wrong within a release.
    """
    adapter = await _designing_adapter(session, connector_id, current_user, resources)
    return await shape_change(lambda: adapter.table_design_options(request.node_id))


@router.post("/{connector_id}/table-design/plan", response_model=TablePlan)
async def plan_table(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    connector_id: uuid.UUID,
    request: TablePlanRequest,
) -> Any:
    """
    The statements a definition would become, composed and not executed.

    Nothing is created and nothing is rolled back: this is a plan, not D46's
    rehearsal, because DDL that runs and is undone still takes locks. It needs
    the level the creation needs — the answer names objects of the schema, and
    a plan is how somebody decides whether to go ahead.

    A definition with problems is an answer rather than a refusal: which object
    is at fault is the useful part, and the editor shows every one of them at
    once.
    """
    adapter = await _designing_adapter(session, connector_id, current_user, resources)
    return await shape_change(lambda: adapter.plan_table(request))


@router.post("/{connector_id}/hypertable-design/state", response_model=HypertableDesignState)
async def hypertable_design_state(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    connector_id: uuid.UUID,
    request: HypertableDesignTarget,
) -> Any:
    """
    A hypertable as its settings editor shows it, with what may change (D207).

    Read at the level the change needs: the answer is for somebody about to
    edit, and lists the indexes and tablespaces the change may name.
    """
    adapter = await adapter_for(
        session, connector_id, current_user, resources, requires="structure"
    )
    if not isinstance(adapter, SupportsHypertableDesign):
        raise Problem(501, "connectors.no_hypertables", error_kind="config")
    return await shape_change(lambda: adapter.hypertable_design_state(request.node_id))


async def _constraining_adapter(
    session: SessionDep,
    connector_id: uuid.UUID,
    current_user: CurrentUser,
    resources: ResourcesDep,
) -> SupportsConstraints:
    adapter = await adapter_for(
        session, connector_id, current_user, resources, requires="structure"
    )
    if not isinstance(adapter, SupportsConstraints):
        raise Problem(501, "connectors.no_constraints", error_kind="config")
    return adapter


@router.post("/{connector_id}/constraints", response_model=CreateConstraintResult)
async def create_constraint(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    data_cache: DataCacheDep,
    connector_id: uuid.UUID,
    request: CreateConstraintRequest,
) -> Any:
    """
    Promise uniqueness over columns, or a reference to another relation.

    The source names the constraint, and rows that already contradict the
    promise are an answer with a count rather than a failure. Only a created
    constraint invalidates what the connector cached.
    """
    adapter = await _constraining_adapter(
        session, connector_id, current_user, resources
    )
    result = await shape_change(lambda: adapter.create_constraint(request))
    if isinstance(result, ConstraintCreated):
        await data_cache.invalidate_connector(connector_id)
    return result


@router.delete("/{connector_id}/constraints", response_model=ConstraintDropped)
async def drop_constraint(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    data_cache: DataCacheDep,
    connector_id: uuid.UUID,
    request: DropConstraintRequest,
) -> ConstraintDropped:
    """Drop one constraint of a relation, without an implicit cascade."""
    adapter = await _constraining_adapter(
        session, connector_id, current_user, resources
    )
    return await _invalidate_after(
        lambda: shape_change(lambda: adapter.drop_constraint(request)),
        data_cache,
        connector_id,
    )


@router.get("/{connector_id}/catalog/path", response_model=list[CatalogNode])
async def read_node_path(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    connector_id: uuid.UUID,
    node_id: str,
) -> Any:
    """
    Every node from the root of the connector down to node_id, node_id last.

    What the id is made of stays the adapter's own business: the client sends
    back the string it was given and receives nodes, never a rule for taking
    one apart. node_id is required — the root of a connector has no path,
    because the root is the connector.
    """
    adapter = await adapter_for(
        session, connector_id, current_user, resources, requires="read"
    )
    if not isinstance(adapter, SupportsNodePath):
        # A source may be able to list children without being able to walk
        # back up: its ids can be opaque handles from someone else's API.
        raise Problem(501, "connectors.no_node_location", error_kind="config")
    try:
        return await adapter.path_to(node_id)
    except NodeNotFound as exc:
        # 404 rather than 502: the source answered, and the answer is that
        # there is no such node. A tab outlives the table it shows.
        raise HTTPException(status_code=404, detail={"message": str(exc)}) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"message": str(exc)}) from exc
    except AdapterError as exc:
        raise HTTPException(
            status_code=502,
            detail={"message": exc.message, "error_kind": exc.error_kind},
        ) from exc


class ActionInfo(ActionAvailability):
    """One action, as much as a client needs to offer and perform it."""

    name: str
    title: str
    destructive: bool
    # The sentence the confirmation asks, when the action has one of its own.
    # Empty for everything that removes what it names, where the client's
    # wording names the node and is better for it.
    question: str | None = None
    # Derived from the action itself rather than declared beside it: a flag and
    # an implementation can disagree, an isinstance check cannot.
    takes_file: bool
    # Whether one filled form may be carried by several files, one request
    # each. Declared by the action rather than derived: both shapes use the
    # same route, and a client needs the answer to offer one picker or a
    # set.
    takes_many_files: bool
    # Whether it can be asked what it would do before it is done. Derived the
    # same way, and for the same reason.
    previews: bool
    requires_plan_review: bool = False
    # Carried out as an owned job through its own route rather than awaited
    # (D123). Derived like the rest; such an action always requires review.
    produces_job: bool = False
    # Whether its form opens a terminal on the node instead of running (D413).
    opens_terminal: bool = False
    # Whether a selection is carried out in one request rather than repeated
    # per node, and whether that one request can be previewed. Derived from
    # the capabilities, so what the API says cannot drift from what the action
    # does — and a client needs both to know which route to call.
    takes_set: bool
    previews_set: bool
    # Whether selecting this action produces bytes through the native browser
    # download transport. Derived from the callable action capability.
    downloads: bool
    prepares_connector: bool = False
    # Opens an address in the browser, at once and without a form (D334).
    opens_address: bool = False
    # The selection subject, or a workflow's destination candidates (D118).
    acts_on: ActsOn
    # The kinds of node it is for. A menu enables it by these at once and the
    # server decides the rest when it is run: asking per tick cost seconds a
    # node on a distant server, and the run asks again anyway.
    applies_to: list[NodeKind]
    # Whether several nodes may be its subject at once.
    bulk: bool = False
    # Where the source wants it offered: the catalog menu, or the row of
    # commands above the rows of the node it acts on (D79).
    offered_in: OfferedIn
    # What to draw for it where it is drawn as a picture. Null everywhere it
    # is a line of a menu, which is where the title is what is read.
    icon: str | None = None
    # Drawn in the head of the node's document view as well (D424).
    in_view: bool = False
    # The submenu it is drawn in, named by the source rather than by the client.
    menu_group: str | None = None
    # The group it stands in over a node's view (D424): compared, not read.
    view_group: str | None = None
    # Whether what the form's fields are on one node can be asked of the source.
    offers_hints: bool = False
    params_schema: dict[str, Any]


class ActionTargets(BaseModel):
    """The nodes a question about actions is asked of.

    None is the root. An empty list is refused rather than read as the root:
    two ways of saying the same thing is one way for a client to mean something
    else. The ceiling bounds the work, since applicability is decided per node.
    """

    node_ids: Annotated[list[str], Field(min_length=1, max_length=1000)] | None = None


class DownloadActionTargets(BaseModel):
    """The non-empty selection one download action receives, and its form."""

    node_ids: Annotated[list[str], Field(min_length=1, max_length=1000)]
    params: dict[str, Any] = {}


class ActionSetRequest(BaseModel):
    """One filled form and the whole selection it is about.

    A separate model rather than a second optional field on `ActionRequest`:
    the two are different requests — one names a node and the other a set —
    and a body where exactly one of two fields must be filled is a shape that
    has to be argued about at every call site.
    """

    node_ids: Annotated[list[str], Field(min_length=1, max_length=1000)]
    params: dict[str, Any] = {}


def _describe(action: Action[Any], availability: ActionAvailability) -> ActionInfo:
    return ActionInfo(
        name=action.name,
        title=say(action.title),
        destructive=action.destructive,
        takes_file=isinstance(action, TakesFile),
        takes_many_files=action.many_files,
        previews=isinstance(action, Previews),
        requires_plan_review=isinstance(action, RequiresReviewedPlan | ProducesJob),
        produces_job=isinstance(action, ProducesJob),
        opens_terminal=isinstance(action, OpensTerminal),
        takes_set=isinstance(action, TakesNodeSet),
        previews_set=isinstance(action, PreviewsSet),
        downloads=isinstance(action, ProducesDownload),
        prepares_connector=isinstance(action, PreparesConnector),
        opens_address=action.opens_address,
        acts_on=action.acts_on,
        applies_to=sorted(action.applies_to),
        bulk=action.bulk,
        offered_in=action.offered_in,
        icon=action.icon,
        in_view=action.in_view,
        menu_group=action.menu_group,
        view_group=action.view_group,
        offers_hints=isinstance(action, OffersFieldHints),
        applicable=availability.applicable,
        available_node_ids=availability.available_node_ids,
        unavailable_reason=say_if(availability.unavailable_reason),
        question=say_if(action.question),
        params_schema=say_schema(action.params_schema()),
    )


async def _action_for_nodes(
    adapter: SupportsActions, action_name: str, node_ids: list[str]
) -> Action[Any]:
    """One bulk action admitted by every selected node, checked together."""
    if len(set(node_ids)) != len(node_ids):
        raise Problem(422, "actions.node_repeated")
    found = await asyncio.gather(
        *(action_for_node(adapter, action_name, node_id) for node_id in node_ids)
    )
    action: Action[Any] | None = found[-1] if found else None
    if action is None:
        raise Problem(422, "actions.no_node")
    if len(node_ids) > 1 and not action.bulk:
        raise Problem(422, "actions.not_bulk", action=say(action.title))
    return action


@router.post("/{connector_id}/actions", response_model=list[ActionInfo])
async def read_actions(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    connector_id: uuid.UUID,
    body: ActionTargets,
) -> Any:
    """
    List actions with availability for this selection or destination candidates.

    Applicability is asked per node rather than per source type: whether a node
    may be renamed depends on its state as well as its kind — the root of a
    connector is an ordinary directory that may not be removed. It arrives as a
    flag on the whole vocabulary rather than as the length of the list, so a
    menu built from this keeps its shape as the user walks the catalog and
    greys out what does not apply. Nothing is allowed by being listed: running
    an action asks `available` again. Ordinary selections must qualify in full;
    destination workflows need one eligible candidate and choose one place.

    A read expressed as a POST for the same reason `fetch` is one: the input is
    a list of opaque identifiers with no bound on its length, and selecting a
    directory of five hundred files leaves no room in a query string.
    """
    adapter, access = await resolve_adapter(
        session, connector_id, current_user, resources, requires="read"
    )
    acting = acting_or_501(adapter)
    targets: list[str | None] = list(body.node_ids) if body.node_ids else [None]
    offers = await asyncio.gather(*(available_or_422(acting, node_id) for node_id in targets))
    # Filtered rather than greyed out: an action the caller may not run is not
    # inapplicable here, it is not theirs, and saying so per action would put
    # the level rules into the menu as well as into the route.
    return [
        _describe(
            action,
            action_availability(
                action, targets, [offer.actions for offer in offers],
                [offer.refusals for offer in offers],
            ),
        )
        for action in await acting.all_actions()
        if at_least(access, action.requires)
    ]


@router.post(
    "/{connector_id}/actions/{action_name}/connector-draft",
    response_model=ConnectorDraft,
)
async def prepare_connector_action(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    connector_id: uuid.UUID,
    action_name: str,
    body: ActionRequest,
) -> ConnectorDraft:
    """Prepare a new connector form without creating a connection or changing files."""
    adapter, access = await resolve_adapter(
        session, connector_id, current_user, resources, requires="read"
    )
    action = await action_for_node(
        acting_or_501(adapter), action_name, body.node_id
    )
    allowed_or_403(action, access)
    if not isinstance(action, PreparesConnector):
        raise Problem(415, "actions.no_connector", action=say(action.title))
    return await perform(lambda: action.prepare_connector(body.node_id, body.params))


@router.post("/{connector_id}/actions/{action_name}", response_model=ActionResult)
async def run_action(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    data_cache: DataCacheDep,
    names: NamesChangedDep,
    connector_id: uuid.UUID,
    action_name: str,
    body: ActionRequest,
) -> Any:
    """
    Perform an action that needs nothing but its parameters.
    """
    adapter, access = await resolve_adapter(
        session, connector_id, current_user, resources, requires="read"
    )
    action = await action_for_node(
        acting_or_501(adapter), action_name, body.node_id
    )
    allowed_or_403(action, access)
    if isinstance(action, RequiresReviewedPlan):
        fingerprint = body.reviewed_fingerprint
        if fingerprint is None:
            raise Problem(422, "actions.plan_not_reviewed")
        return await _invalidate_after(
            lambda: perform(lambda: action.perform_reviewed(body.node_id, body.params, fingerprint)),
            data_cache,
            connector_id,
            even_on_failure=True,
            names=names,
        )
    if not isinstance(action, TakesParams):
        raise Problem(415, "actions.other_transport", action=say(action.title))
    return await _invalidate_after(
        lambda: perform(lambda: action.perform(body.node_id, body.params)),
        data_cache,
        connector_id,
        names=names,
    )


@router.post(
    "/{connector_id}/actions/{action_name}/preview", response_model=ActionPreview
)
async def preview_action(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    connector_id: uuid.UUID,
    action_name: str,
    body: ActionRequest,
) -> Any:
    """
    What one action would do, without doing it.

    Asked again whenever the form changes, because the answer depends on the
    parameters — a cascade takes things with it that a plain drop does not.
    Nothing is written and nothing the connector cached is dropped: this is a
    question, and the source answers it in its own words.

    It needs the level the action itself needs. Reading what a drop would
    destroy is not a lesser thing than the drop for anyone deciding whether it
    is safe, and the answer names objects the caller may not otherwise see.
    """
    adapter, access = await resolve_adapter(
        session, connector_id, current_user, resources, requires="read"
    )
    target = body.node_id or None
    action = await action_for_node(acting_or_501(adapter), action_name, target)
    allowed_or_403(action, access)
    if not isinstance(action, Previews):
        raise Problem(501, "actions.no_preview_first", error_kind="config", action=say(action.title))
    return await perform(lambda: action.preview(target, body.params))


@router.post(
    "/{connector_id}/actions/{action_name}/hints",
    response_model=FieldHints,
)
async def action_field_hints(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    connector_id: uuid.UUID,
    action_name: str,
    body: ActionRequest,
) -> Any:
    """
    What the fields of one action's form are for one node: what each may be
    set to, and which take a number rather than an instant.

    Asked when the form opens. The level is the action's own, as for a
    preview: the choices name columns, indexes and tablespaces of the node.
    """
    adapter, access = await resolve_adapter(
        session, connector_id, current_user, resources, requires="read"
    )
    target = body.node_id or None
    action = await action_for_node(acting_or_501(adapter), action_name, target)
    allowed_or_403(action, access)
    if not isinstance(action, OffersFieldHints):
        raise Problem(501, "actions.no_hints", error_kind="config", action=say(action.title))
    return await perform(lambda: action.field_hints(target))


@router.post("/{connector_id}/actions/{action_name}/set", response_model=ActionResult)
async def run_action_on_set(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    data_cache: DataCacheDep,
    names: NamesChangedDep,
    connector_id: uuid.UUID,
    action_name: str,
    body: ActionSetRequest,
) -> Any:
    """
    Perform one action on a whole selection, in one request.

    For an action whose answer is about the set rather than about each node in
    it: dropping three relations that depend on each other succeeds together
    and is refused apart. Every node is checked exactly as it is for a single
    request, and an action that does not take a set says so with 415 rather
    than quietly acting on the first of them.
    """
    adapter, access = await resolve_adapter(
        session, connector_id, current_user, resources, requires="read"
    )
    acting = acting_or_501(adapter)
    if len(set(body.node_ids)) != len(body.node_ids):
        raise Problem(422, "actions.node_repeated")
    action, admitted, refused = await _admitted(acting, action_name, body.node_ids)
    if len(body.node_ids) > 1 and not action.bulk:
        raise Problem(422, "actions.not_bulk", action=say(action.title))
    allowed_or_403(action, access)
    if not isinstance(action, TakesNodeSet):
        raise Problem(415, "actions.one_node_at_a_time", action=say(action.title))
    set_action = action
    return await _invalidate_after(
        lambda: _perform_in_parts(set_action, admitted, refused, body.params),
        data_cache,
        connector_id,
        names=names,
    )


def _refusal(node_id: str, exc: HTTPException) -> NodeRefusal:
    detail = exc.detail
    if isinstance(exc, Problem):
        problem = ProblemDetail.model_validate(detail)
        return NodeRefusal(node_id=node_id, message=problem.message, problem=problem)
    if isinstance(detail, dict) and isinstance(detail.get("message"), str):
        return NodeRefusal(node_id=node_id, message=detail["message"])
    if isinstance(detail, list) and detail and isinstance(detail[0], dict):
        return NodeRefusal(node_id=node_id, message=str(detail[0].get("msg", "")))
    return NodeRefusal(node_id=node_id, message=str(detail))


async def _admitted(
    adapter: SupportsActions, action_name: str, node_ids: list[str]
) -> tuple[Action[Any], list[str], list[NodeRefusal]]:
    """The action, the nodes that admit it, and why the others do not.

    Asked side by side. A node that does not admit the action is one line of
    the answer rather than a refusal of the whole selection; when none does,
    the first node's refusal is the answer.
    """
    try:
        action = adapter.action(action_name)
    except UnknownAction as exc:
        raise Problem(404, "actions.unknown", name=action_name) from exc

    async def check(node_id: str) -> NodeRefusal | None:
        try:
            await action_for_node(adapter, action_name, node_id)
        except HTTPException as exc:
            return _refusal(node_id, exc)
        return None

    answers = await asyncio.gather(*(check(node_id) for node_id in node_ids))
    if all(answer is not None for answer in answers):
        await action_for_node(adapter, action_name, node_ids[0])
    admitted = [node_id for node_id, answer in zip(node_ids, answers, strict=True) if answer is None]
    return action, admitted, [answer for answer in answers if answer is not None]


async def _perform_in_parts(
    action: TakesNodeSet,
    node_ids: list[str],
    refused: list[NodeRefusal],
    params: dict[str, Any],
) -> ActionResult:
    """The set in one request, and node by node when the source refuses it.

    The whole set first, because that is what makes relations that depend on
    each other go together. Refused, each node is tried alone, and the round
    is repeated while it still frees something: a view dropped in one round
    lets the table it read be dropped in the next. What is left is said node
    by node, and when nothing at all was done the first refusal is the answer.
    """
    if len(node_ids) > 1:
        try:
            whole = await perform(lambda: action.perform_on_set(node_ids, params))
        except HTTPException:
            pass
        else:
            return whole.model_copy(update={"refused": refused}) if refused else whole
    elif not refused:
        return await perform(lambda: action.perform_on_set(node_ids, params))
    done: list[ActionResult] = []
    failed: dict[str, HTTPException] = {}
    pending = list(node_ids)
    progressed = True
    while pending and progressed:
        progressed = False
        still: list[str] = []
        for node_id in pending:
            try:
                done.append(await perform(partial(action.perform_on_set, [node_id], params)))
                progressed = True
            except HTTPException as exc:
                failed[node_id] = exc
                still.append(node_id)
        pending = still
    if not done:
        raise failed[pending[0]]
    reloads = list(dict.fromkeys(node for result in done for node in result.reload_node_ids))
    return ActionResult(
        message="; ".join(result.message for result in done),
        reload_node_ids=reloads,
        made_node_ids=list(dict.fromkeys(node for result in done for node in result.made_node_ids)),
        refused=[*refused, *(_refusal(node_id, failed[node_id]) for node_id in pending)],
    )


@router.post(
    "/{connector_id}/actions/{action_name}/set/preview", response_model=ActionPreview
)
async def preview_action_on_set(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    connector_id: uuid.UUID,
    action_name: str,
    body: ActionSetRequest,
) -> Any:
    """
    Ask what one action would do to a whole selection, without doing it.
    """
    adapter, access = await resolve_adapter(
        session, connector_id, current_user, resources, requires="read"
    )
    action = await _action_for_nodes(
        acting_or_501(adapter), action_name, body.node_ids
    )
    allowed_or_403(action, access)
    if not isinstance(action, PreviewsSet):
        raise Problem(415, "actions.no_preview", action=say(action.title))
    return await perform(lambda: action.preview_on_set(body.node_ids, body.params))


@router.post(
    "/{connector_id}/actions/{action_name}/download",
    response_model=ActionDownloadReady,
)
async def prepare_action_download(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    connector_id: uuid.UUID,
    action_name: str,
    body: DownloadActionTargets,
) -> ActionDownloadReady:
    """Issue a short-lived native-browser ticket for one download action."""
    adapter, access = await resolve_adapter(
        session, connector_id, current_user, resources, requires="read"
    )
    action = await _action_for_nodes(
        acting_or_501(adapter), action_name, body.node_ids
    )
    allowed_or_403(action, access)
    if not isinstance(action, ProducesDownload):
        raise Problem(415, "actions.no_download", action=say(action.title))
    ticket = action_downloads.issue_action_download_ticket(
        user_id=current_user.id,
        connector_id=connector_id,
        action_name=action_name,
        node_ids=body.node_ids,
        params=body.params,
    )
    return ActionDownloadReady(
        download_url=action_downloads.action_download_url(ticket)
    )


@router.post("/{connector_id}/actions/{action_name}/file", response_model=ActionResult)
async def run_action_with_file(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    data_cache: DataCacheDep,
    names: NamesChangedDep,
    connector_id: uuid.UUID,
    action_name: str,
    file: Annotated[UploadFile, File()],
    node_id: Annotated[str, Form()] = "",
    params: Annotated[str, Form()] = "{}",
) -> Any:
    """
    Perform an action that carries a file.

    A second route rather than a second body type on the first: HTTP has two
    shapes of request body, and each refuses an action of the other transport.
    Parameters travel as a JSON field of the form, so the action validates them
    by the same model either way.
    """
    adapter, access = await resolve_adapter(
        session, connector_id, current_user, resources, requires="read"
    )
    target = node_id or None
    action = await action_for_node(acting_or_501(adapter), action_name, target)
    allowed_or_403(action, access)
    if not isinstance(action, TakesFile):
        raise Problem(415, "actions.no_file", action=say(action.title))

    try:
        given = json.loads(params)
    except json.JSONDecodeError as exc:
        raise Problem(422, "actions.params_not_json") from exc
    if not isinstance(given, dict):
        raise Problem(422, "actions.params_not_object")

    return await _invalidate_after(
        lambda: perform(lambda: action.perform_with_file(target, given, file)),
        data_cache,
        connector_id,
        names=names,
    )


@router.get("/{connector_id}/grants", response_model=GrantsPublic)
async def read_grants(
    session: SessionDep, current_user: CurrentUser, connector_id: uuid.UUID
) -> Any:
    """Who else may reach this connection, and at what level.

    The owner's business alone. Somebody holding a grant sees that the
    connection is shared with them and not who else has it: that is a list of
    people, and it is not theirs to read.
    """
    await get_or_404(session, connector_id, current_user, requires="own")
    return GrantsPublic(
        data=[
            GrantPublic(
                user_id=user.id,
                email=user.email,
                full_name=user.full_name,
                access=access,
            )
            for user, access in await crud.list_grants(
                session, connector_id=connector_id
            )
        ]
    )


@router.put("/{connector_id}/grants", response_model=GrantPublic)
async def write_grant(
    session: SessionDep,
    current_user: CurrentUser,
    connector_id: uuid.UUID,
    body: GrantWrite,
) -> Any:
    """Give somebody a level on this connection, or change the one they have.

    One route for both because they are the same statement: this person's
    standing is now this. A client that had to know whether a grant already
    existed would race with another window of the same owner.
    """
    await get_or_404(session, connector_id, current_user, requires="own")
    if body.user_id == current_user.id:
        raise HTTPException(
            status_code=422,
            detail=[
                {
                    "loc": ["body", "user_id"],
                    "msg": say("You already own this connection"),
                    "type": "value_error",
                }
            ],
        )
    user = await session.get(User, body.user_id)
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=422,
            detail=[
                {
                    "loc": ["body", "user_id"],
                    "msg": say("No such user"),
                    "type": "value_error",
                }
            ],
        )
    grant = await crud.set_grant(
        session,
        connector_id=connector_id,
        user_id=body.user_id,
        access=body.access,
    )
    return GrantPublic(
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        access=grant.access,
    )


@router.delete("/{connector_id}/grants/{user_id}")
async def revoke_grant(
    session: SessionDep,
    current_user: CurrentUser,
    connector_id: uuid.UUID,
    user_id: uuid.UUID,
) -> Message:
    """Take a level away.

    Nothing cached needs clearing: a cache entry is keyed by the caller who
    filled it, and the person who lost the grant can no longer reach a route
    that would read one.
    """
    await get_or_404(session, connector_id, current_user, requires="own")
    if not await crud.remove_grant(
        session, connector_id=connector_id, user_id=user_id
    ):
        raise Problem(404, "access.grant_not_found")
    return Message(message=say("Access revoked"))
