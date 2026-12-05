from collections.abc import AsyncIterator, Mapping, Sequence
from contextlib import AbstractAsyncContextManager
from typing import Any

from app.adapters.actions import Action, ActionType
from app.adapters.cache import CacheArea
from app.adapters.catalog import CatalogNode
from app.adapters.cloud import CloudAccess
from app.adapters.column_changes import (
    AddColumnRequest,
    ColumnChangeResult,
    ColumnTypeChangeResult,
    ColumnTypeRequest,
    DropColumnRequest,
    RenameColumnRequest,
)
from app.adapters.content import ContentRequest, ContentResult
from app.adapters.database_ids import relation_in
from app.adapters.documents import (
    DocumentChanged,
    DocumentChangeRequest,
    DocumentInserted,
    DocumentInsertRequest,
    DocumentsPage,
    DocumentsRequest,
)
from app.adapters.export import ExportBatch, ExportRequest
from app.adapters.features import SourceFeatures
from app.adapters.fetch import FetchRequest, FetchResult
from app.adapters.indexes import (
    CreateIndexRequest,
    CreateIndexResult,
    DropIndexRequest,
    IndexDropped,
)
from app.adapters.metrics import MetricPreset, MetricSample
from app.adapters.mongodb.actions import MONGODB_ACTION_TYPES, MongodbActions
from app.adapters.mongodb.backup import MongodbBackup
from app.adapters.mongodb.catalog import MongodbCatalog
from app.adapters.mongodb.console import console_program
from app.adapters.mongodb.content import MongodbContent
from app.adapters.mongodb.documents import MongodbDocuments
from app.adapters.mongodb.export import MongodbExport
from app.adapters.mongodb.fetch import MongodbFetch
from app.adapters.mongodb.metrics import PRESETS as METRIC_PRESETS
from app.adapters.mongodb.metrics import MongodbMetrics
from app.adapters.mongodb.options import MongodbOptions, container_options
from app.adapters.mongodb.query import MongodbExecution, MongodbQuery
from app.adapters.mongodb.relation import MongodbRelation
from app.adapters.mongodb.report_pages import report_page
from app.adapters.mongodb.reports import in_section, report_for
from app.adapters.mongodb.row_commands import MongodbRowCommands
from app.adapters.mongodb.samples import MongodbSamples
from app.adapters.mongodb.search import MongodbSearch
from app.adapters.mongodb.session import (
    MongodbSession,
    compose_url,
    compose_url_with_password,
    options_from_url,
)
from app.adapters.mongodb.structure import MongodbStructure
from app.adapters.mongodb.summary import MongodbSummaries
from app.adapters.mongodb.table_copy import DIALECT, MongodbTableCopy
from app.adapters.mongodb.update import MongodbUpdate
from app.adapters.protocol import (
    AdapterError,
    BackupAvailability,
    BackupProgram,
    ConnectionCheckResult,
)
from app.adapters.query import (
    GeneratedQuery,
    GenerateQueryRequest,
    PreparedScript,
    QueryMetadata,
    QueryMetadataRequest,
    QueryProfile,
    QueryRequest,
)
from app.adapters.registry import AdapterContext, CatalogFace, ContainerImage, register
from app.adapters.relation import RelationModel, RelationModelsRequest
from app.adapters.resources import Pooling
from app.adapters.row_cards import (
    CardLayout,
    laid_out,
)
from app.adapters.row_commands import RowCommand, RowCommandResult
from app.adapters.search import (
    LastSearch,
    NameBatch,
    NodeSearchRequest,
    NodeSearchResult,
    SearchBounds,
    SearchedField,
    SourceCost,
)
from app.adapters.summary import NodeSummary
from app.adapters.table_copy import (
    Arrived,
    CopiedTable,
    RowsOf,
    TableCopyPlan,
    TableCopyRequest,
    TableRows,
)
from app.adapters.terminal import ConsoleProgram
from app.adapters.tunnels import TunnelAccess
from app.adapters.update import (
    DeleteRowsRequest,
    DeleteRowsResult,
    InsertRowRequest,
    InsertRowResult,
    InsertRowsRequest,
    InsertRowsResult,
    UpdateCellRequest,
    UpdateCellResult,
    UpdateCellsRequest,
    UpdateCellsResult,
)
from app.core.schemas import get_datetime_utc
from app.core.translation import N_, say


def _as_text(value: Any) -> str:
    return value if isinstance(value, str) else ""


def _as_port(value: Any) -> int | None:
    """A form value read as a port, as PostgreSQL's draft reads one."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.isdigit():
        return int(value)
    return None


def _address(options: Mapping[str, Any]) -> dict[str, Any] | None:
    host = options.get("host")
    if not isinstance(host, str) or host == "":
        return None
    named = options.get("auth_method") == "user_password"
    return {
        "host": host,
        "port": _as_port(options.get("port")),
        "user": _as_text(options.get("user")) if named else "",
        "database": _as_text(options.get("database")),
        "auth_source": _as_text(options.get("auth_source")) if named else "",
        "tls": options.get("tls_mode", "disabled") != "disabled",
        "srv": options.get("srv") is True,
    }


class MongodbAdapter:
    """Facade over a session and the capabilities built on it (D2b).

    What a source of this type cannot do yet it does not claim: a capability
    arrives as a module composed here, and the registry reads it off the class.
    """

    def __init__(
        self,
        options: MongodbOptions,
        pooling: Pooling | None = None,
        tunnels: TunnelAccess | None = None,
        cloud: CloudAccess | None = None,
    ) -> None:
        self._session = MongodbSession(options, pooling, tunnels, cloud)
        self._catalog = MongodbCatalog(self._session)
        self._relation = MongodbRelation(self._session)
        self._fetch = MongodbFetch(self._session, self._relation)
        self._content = MongodbContent(self._relation)
        self._documents = MongodbDocuments(self._session, self._relation, self._fetch)
        self._update = MongodbUpdate(self._session, self._relation)
        self._structure = MongodbStructure(self._session, self._relation)
        self._export = MongodbExport(self._session, self._fetch)
        self._row_commands = MongodbRowCommands(self._session)
        self._search = MongodbSearch(self._session, self._catalog)
        self._actions = MongodbActions(self._session, self._catalog)
        self._table_copy = MongodbTableCopy(self._session)
        self._backup = MongodbBackup(self._session, options)
        self._metrics = MongodbMetrics(self._session)
        self._samples = MongodbSamples(self._session)
        self._summaries = MongodbSummaries(self._relation)
        self._query = MongodbQuery(self._session, self._relation)

    table_copy_dialect = DIALECT

    @property
    def table_copy_database(self) -> str:
        return self._table_copy.table_copy_database

    async def describe_for_copy(self, node_ids: list[str]) -> list[CopiedTable]:
        return await self._table_copy.describe_for_copy(node_ids)

    async def free_table_names(self, place_node_id: str, wanted: list[str]) -> list[str]:
        return await self._table_copy.free_table_names(place_node_id, wanted)

    async def copied_node_id(self, place_node_id: str, name: str) -> str:
        return relation_in(place_node_id, name)

    async def plan_table_copy(self, request: TableCopyRequest) -> TableCopyPlan:
        return await self._table_copy.plan_table_copy(request)

    def reading_tables(self) -> AbstractAsyncContextManager[TableRows]:
        return self._table_copy.reading_tables()

    async def carry_table_copy(
        self, request: TableCopyRequest, rows_of: RowsOf, arrived: Arrived
    ) -> None:
        """Collections made, documents loaded, indexes built; all dropped on failure (D291)."""
        await self._table_copy.carry_table_copy(request, rows_of, arrived)

    async def install_sample_data(self) -> str:
        """The lab, in a database of its own, for a server started here (D294)."""
        return await self._samples.install_sample_data()

    async def metric_samples(self) -> list[MetricSample]:
        """serverStatus and the database's size, per poll (D293)."""
        return await self._metrics.metric_samples()

    @classmethod
    def metric_presets(cls) -> tuple[MetricPreset, ...]:
        return METRIC_PRESETS

    async def backup_availability(self) -> BackupAvailability:
        return await self._backup.backup_availability()

    async def backup_program(self, *, into: str) -> BackupProgram:
        """mongodump of the connection's database into one archive (D292)."""
        return await self._backup.backup_program(into=into)

    async def restore_program(self, *, from_file: str) -> BackupProgram:
        return await self._backup.restore_program(from_file=from_file)

    async def restore_inventory_program(self, *, from_file: str) -> BackupProgram:
        return await self._backup.restore_inventory_program(from_file=from_file)

    def validate_restore_inventory(self, lines: Sequence[str]) -> None:
        self._backup.validate_restore_inventory(lines)

    def restore_archive_reason(self, head: bytes) -> str | None:
        return self._backup.restore_archive_reason(head)

    @classmethod
    def cache_ttl(cls, area: CacheArea) -> float:
        """The windows PostgreSQL keeps, for the same kinds of answer."""
        if area in {"metadata", "relation"}:
            return 300.0
        return 30.0 if area == "catalog" else 10.0

    @classmethod
    def options_from_url(cls, url: str) -> dict[str, Any]:
        return options_from_url(url)

    @classmethod
    def draft_connection_string(cls, options: Mapping[str, Any]) -> str | None:
        address = _address(options)
        return None if address is None else compose_url(**address)

    @classmethod
    def connection_url_with_password(cls, options: Mapping[str, Any]) -> str | None:
        address = _address(options)
        if address is None:
            return None
        password = options.get("password") if address["user"] else ""
        return compose_url_with_password(
            **address, password=password if isinstance(password, str) else ""
        )

    def connection_string(self) -> str:
        return self._session.connection_string()

    async def check_connection(self) -> ConnectionCheckResult:
        return await self._session.check()

    async def source_features(self) -> SourceFeatures:
        try:
            version: str | None = f"MongoDB {(await self._session.profile()).text}"
        except AdapterError:
            version = None
        return SourceFeatures(
            observed_at=get_datetime_utc(), server_version=version, features=[]
        )

    async def list_children(self, node_id: str | None) -> list[CatalogNode]:
        return await self._catalog.list_children(node_id)

    async def path_to(self, node_id: str) -> list[CatalogNode]:
        return await self._catalog.path_to(node_id)

    def row_card(self, node_id: str) -> CardLayout | None:
        report = report_for(node_id)
        return laid_out(report.card, report.title) if report is not None else None

    async def fetch(self, request: FetchRequest) -> FetchResult:
        report = report_for(request.node_id)
        if report is not None:
            return await report_page(self._session, report, request)
        if in_section(request.node_id):
            raise ValueError(
                say('"{node_id}" is not a report of this source', node_id=request.node_id)
            )
        return await self._fetch.fetch(request)

    def export_rows(self, request: ExportRequest) -> AsyncIterator[ExportBatch]:
        return self._export.export_rows(request)

    def row_commands(self, node_id: str) -> list[RowCommand]:
        return self._row_commands.for_node(node_id)

    async def run_row_command(
        self, node_id: str, name: str, keys: Sequence[str]
    ) -> RowCommandResult:
        """Stop an operation from its report (D289)."""
        return await self._row_commands.run(node_id, name, keys)

    def enumerate_names(self, limit: int, bounds: SearchBounds) -> AsyncIterator[NameBatch]:
        return self._search.enumerate_names(limit, bounds)

    async def search_nodes(
        self, request: NodeSearchRequest, bounds: SearchBounds | None = None
    ) -> NodeSearchResult:
        return await self._search.search_nodes(request, bounds)

    @classmethod
    def search_cost(cls, field: SearchedField, last: LastSearch | None) -> SourceCost:
        """Names are a listing per database; fields are not searched (D289)."""
        return "cheap" if field == "names" else "costly"

    @classmethod
    def action_types(cls) -> tuple[ActionType, ...]:
        return MONGODB_ACTION_TYPES

    async def available(self, node_id: str | None) -> list[Action[Any]]:
        return await self._actions.available(node_id)

    def action(self, name: str) -> Action[Any]:
        return self._actions.action(name)

    async def all_actions(self) -> list[Action[Any]]:
        return await self._actions.all_actions()

    async def relation_model(self, node_id: str) -> RelationModel:
        return await self._relation.relation_model(node_id)

    async def relation_models_for_nodes(
        self, request: RelationModelsRequest
    ) -> list[RelationModel]:
        return await self._relation.relation_models_for_nodes(request.node_ids)

    async def node_summary(self, node_id: str) -> NodeSummary:
        return await self._summaries.node_summary(node_id)

    async def read_content(self, request: ContentRequest) -> ContentResult:
        return await self._content.read_content(request)

    def query_profile(self) -> QueryProfile:
        return self._query.profile()

    def prepare_query(self, text: str) -> PreparedScript:
        """The shell's syntax read as driver calls, never run as JavaScript (D296)."""
        return self._query.prepare(text)

    def open_query(self, request: QueryRequest) -> MongodbExecution:
        return self._query.open(request)

    async def query_metadata(self, request: QueryMetadataRequest) -> QueryMetadata:
        return await self._query.metadata(request)

    async def generate_query(self, request: GenerateQueryRequest) -> GeneratedQuery:
        return await self._query.generate(request)

    async def read_documents(self, request: DocumentsRequest) -> DocumentsPage:
        return await self._documents.read_documents(request)

    async def insert_document(self, request: DocumentInsertRequest) -> DocumentInserted:
        return await self._documents.insert_document(request)

    async def change_document(self, request: DocumentChangeRequest) -> DocumentChanged:
        """The fields that differ, if the document is still the one read (D295)."""
        return await self._documents.change_document(request)

    async def update_cell(self, request: UpdateCellRequest) -> UpdateCellResult:
        """One field of one document, if it is still the document read (D287)."""
        return await self._update.update_cell(request)

    async def update_cells(self, request: UpdateCellsRequest) -> UpdateCellsResult:
        return await self._update.update_cells(request)

    async def insert_row(self, request: InsertRowRequest) -> InsertRowResult:
        return await self._update.insert_row(request)

    async def insert_rows(self, request: InsertRowsRequest) -> InsertRowsResult:
        return await self._update.insert_rows(request)

    async def delete_rows(self, request: DeleteRowsRequest) -> DeleteRowsResult:
        return await self._update.delete_rows(request)

    async def add_column(self, request: AddColumnRequest) -> ColumnChangeResult:
        """The field, null, in every document without it (D288)."""
        return await self._structure.add_column(request)

    async def drop_column(self, request: DropColumnRequest) -> ColumnChangeResult:
        return await self._structure.drop_column(request)

    async def rename_column(self, request: RenameColumnRequest) -> ColumnChangeResult:
        return await self._structure.rename_column(request)

    async def change_column_type(self, request: ColumnTypeRequest) -> ColumnTypeChangeResult:
        """Converted by the server, counted first and refused if any would not."""
        return await self._structure.change_column_type(request)

    async def create_index(self, request: CreateIndexRequest) -> CreateIndexResult:
        return await self._structure.create_index(request)

    async def drop_index(self, request: DropIndexRequest) -> IndexDropped:
        return await self._structure.drop_index(request)

    async def console_program(self) -> ConsoleProgram:
        """mongosh, signed in as this connection, in a container (D286)."""
        return await console_program(self._session)


@register(
    name="mongodb",
    title=N_("MongoDB"),
    category="document",
    description=N_(
        "A MongoDB server. Browse databases, collections and views, and read "
        "documents a page at a time as rows, their fields found from the "
        "documents themselves, with sorting and filtering done by the server, "
        "and work in mongosh in a terminal."
    ),
    options_schema=MongodbOptions,
    adapter_class=MongodbAdapter,
    images=(ContainerImage(("mongo",), 27017, container_options),),
    # A server of one's own, and Atlas, whose card fills in its seed list,
    # TLS and the database its users live in (D457).
    faces=(
        CatalogFace(key="mongodb", title=N_("MongoDB"), templates=("mongodb",)),
        CatalogFace(
            key="mongodb-atlas",
            title=N_("MongoDB Atlas"),
            options={"srv": True, "tls_mode": "verify_full", "auth_source": "admin"},
            note=N_(
                "Paste the address from Connect, Drivers on the cluster's page "
                "into URL, and allow this server's address under Network Access. "
                "Free and shared clusters keep other people's operations, "
                "connections, users and roles to themselves."
            ),
            note_link="https://cloud.mongodb.com/",
        ),
        CatalogFace(
            key="aws-documentdb",
            title=N_("Amazon DocumentDB"),
            # Signed by RDS's authorities; its refusal of retryable writes is
            # read from its address (D510).
            options={"port": 27017, "tls_mode": "verify_full", "tls_trust": "amazon_rds"},
            note=N_(
                "Use the cluster endpoint, reachable from this server only inside its "
                "VPC: through an SSH tunnel to a machine there. Sign in with a database "
                "user or a password kept in Secrets Manager. DocumentDB speaks most of "
                "MongoDB's API; what it lacks is refused with the server's reason."
            ),
            note_link="https://docs.aws.amazon.com/documentdb/latest/developerguide/connect_programmatically.html",
        ),
    ),
)
def _build(options: MongodbOptions, context: AdapterContext) -> MongodbAdapter:
    return MongodbAdapter(options, context.pooling, context.tunnels, context.cloud)
