from collections.abc import AsyncIterator, Mapping
from contextlib import AbstractAsyncContextManager
from typing import Any

from app.adapters.actions import Action, ActionType
from app.adapters.cache import CacheArea
from app.adapters.cassandra.actions import (
    CASSANDRA_ACTION_TYPES,
    CassandraActions,
    DropRelation,
    create_keyspace,
)
from app.adapters.cassandra.catalog import CassandraCatalog
from app.adapters.cassandra.console import console_program
from app.adapters.cassandra.content import CassandraContent
from app.adapters.cassandra.design import CassandraTableDesign
from app.adapters.cassandra.export import CassandraExport
from app.adapters.cassandra.features import CassandraFeatures
from app.adapters.cassandra.fetch import CassandraFetch
from app.adapters.cassandra.inspection import Inspector
from app.adapters.cassandra.metadata import CassandraGeneration, CassandraMetadata
from app.adapters.cassandra.metrics import PRESETS as METRIC_PRESETS
from app.adapters.cassandra.metrics import CassandraMetrics
from app.adapters.cassandra.options import CassandraOptions
from app.adapters.cassandra.query import CassandraExecution, CassandraQuery
from app.adapters.cassandra.relation import CassandraRelation
from app.adapters.cassandra.reports import report_for
from app.adapters.cassandra.samples import CassandraSamples
from app.adapters.cassandra.search import CassandraSearch
from app.adapters.cassandra.session import (
    CassandraSession,
    compose_url,
    compose_url_with_password,
    options_from_url,
)
from app.adapters.cassandra.structure import CassandraStructure
from app.adapters.cassandra.summary import CassandraSummaries
from app.adapters.cassandra.table_copy import DIALECT, CassandraTableCopy
from app.adapters.cassandra.update import CassandraUpdate
from app.adapters.catalog import CatalogNode
from app.adapters.column_changes import (
    AddColumnRequest,
    ColumnChangeResult,
    DropColumnRequest,
    RenameColumnRequest,
)
from app.adapters.content import ContentRequest, ContentResult
from app.adapters.database_ids import database_id, relation_in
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
from app.adapters.protocol import ConnectionCheckResult
from app.adapters.query import (
    GeneratedQuery,
    GenerateQueryRequest,
    PreparedScript,
    QueryMetadata,
    QueryMetadataRequest,
    QueryProfile,
    QueryRequest,
)
from app.adapters.registry import AdapterContext, CatalogFace, register
from app.adapters.relation import RelationModel, RelationModelsRequest
from app.adapters.resources import Pooling
from app.adapters.row_cards import (
    CardLayout,
    laid_out,
)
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
from app.adapters.table_design import TableDesignOptions, TablePlan, TablePlanRequest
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
from app.core.translation import N_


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


def _user_of(options: Mapping[str, Any]) -> str:
    return (
        _as_text(options.get("user"))
        if options.get("auth_method") != "no_password"
        else ""
    )


class CassandraAdapter:
    """Facade over a session and the capabilities built on it (D2b).

    What a source of this type cannot do yet it does not claim: a capability
    arrives as a module composed here, and the registry reads it off the class.
    """

    def __init__(
        self,
        options: CassandraOptions,
        pooling: Pooling | None = None,
        tunnels: TunnelAccess | None = None,
    ) -> None:
        self._session = CassandraSession(options, pooling, tunnels)
        self._inspector = Inspector(self._session)
        self._features = CassandraFeatures(self._session)
        self._catalog = CassandraCatalog(self._session, self._inspector)
        self._relation = CassandraRelation(self._inspector)
        self._fetch = CassandraFetch(self._session, self._relation)
        self._content = CassandraContent(self._session, self._relation)
        self._summaries = CassandraSummaries(self._relation)
        self._query = CassandraQuery(self._session, self._inspector)
        self._update = CassandraUpdate(self._session, self._relation)
        self._structure = CassandraStructure(
            self._session, self._relation, self._inspector
        )
        self._actions = CassandraActions(self._session, self._catalog, self._inspector)
        self._design = CassandraTableDesign(
            self._session, self._catalog, self._inspector
        )
        self._metadata = CassandraMetadata(self._session, self._inspector)
        self._search = CassandraSearch(self._session, self._inspector)
        self._export = CassandraExport(self._session, self._fetch)
        self._samples = CassandraSamples(self._session)
        self._metrics = CassandraMetrics(self._session)
        self._table_copy = CassandraTableCopy(self._session, self._inspector)
        self._generation = CassandraGeneration(self._inspector)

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
        host = options.get("host")
        if not isinstance(host, str) or host == "":
            return None
        return compose_url(
            host=host,
            port=_as_port(options.get("port")),
            user=_user_of(options),
            keyspace=_as_text(options.get("keyspace")),
            secure=options.get("tls_mode", "disabled") != "disabled",
        )

    @classmethod
    def connection_url_with_password(cls, options: Mapping[str, Any]) -> str | None:
        host = options.get("host")
        if not isinstance(host, str) or host == "":
            return None
        password = options.get("password")
        return compose_url_with_password(
            host=host,
            port=_as_port(options.get("port")),
            user=_user_of(options),
            keyspace=_as_text(options.get("keyspace")),
            secure=options.get("tls_mode", "disabled") != "disabled",
            password=password if isinstance(password, str) else "",
        )

    def connection_string(self) -> str:
        return self._session.connection_string()

    async def check_connection(self) -> ConnectionCheckResult:
        return await self._session.check()

    async def source_features(self) -> SourceFeatures:
        return await self._features.source_features()

    async def list_children(self, node_id: str | None) -> list[CatalogNode]:
        return await self._catalog.list_children(node_id)

    async def path_to(self, node_id: str) -> list[CatalogNode]:
        return await self._catalog.path_to(node_id)

    def row_card(self, node_id: str) -> CardLayout | None:
        report = report_for(node_id)
        return laid_out(report.card, report.title) if report is not None else None

    async def fetch(self, request: FetchRequest) -> FetchResult:
        """A page by offset, served from the paging state before it (D342)."""
        return await self._fetch.fetch(request)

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

    async def update_cell(self, request: UpdateCellRequest) -> UpdateCellResult:
        """A row found by its key, changed only when it reads as it did (D345)."""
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
        return await self._structure.add_column(request)

    async def drop_column(self, request: DropColumnRequest) -> ColumnChangeResult:
        return await self._structure.drop_column(request)

    async def rename_column(self, request: RenameColumnRequest) -> ColumnChangeResult:
        """Only a column of the primary key: CQL renames nothing else (D346)."""
        return await self._structure.rename_column(request)

    async def create_index(self, request: CreateIndexRequest) -> CreateIndexResult:
        return await self._structure.create_index(request)

    async def drop_index(self, request: DropIndexRequest) -> IndexDropped:
        return await self._structure.drop_index(request)

    table_copy_dialect = DIALECT

    @property
    def table_copy_database(self) -> str:
        return self._table_copy.table_copy_database

    async def describe_for_copy(self, node_ids: list[str]) -> list[CopiedTable]:
        return await self._table_copy.describe_for_copy(node_ids)

    async def free_table_names(
        self, place_node_id: str, wanted: list[str]
    ) -> list[str]:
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
        """Types and tables made, rows written, indexes built; undone on failure (D354)."""
        await self._table_copy.carry_table_copy(request, rows_of, arrived)

    async def metric_samples(self) -> list[MetricSample]:
        """Clients, size and, on Cassandra, its thread pools, per poll (D353)."""
        return await self._metrics.metric_samples()

    @classmethod
    def metric_presets(cls) -> tuple[MetricPreset, ...]:
        return METRIC_PRESETS

    async def install_sample_data(self) -> str:
        """The lab, in a keyspace of its own, for a node started here (D352)."""
        return await self._samples.install_sample_data()

    def export_rows(self, request: ExportRequest) -> AsyncIterator[ExportBatch]:
        return self._export.export_rows(request)

    def enumerate_names(
        self, limit: int, bounds: SearchBounds
    ) -> AsyncIterator[NameBatch]:
        return self._search.enumerate_names(limit, bounds)

    async def search_nodes(
        self, request: NodeSearchRequest, bounds: SearchBounds | None = None
    ) -> NodeSearchResult:
        return await self._search.search_nodes(request, bounds)

    async def search_columns(
        self, request: NodeSearchRequest, bounds: SearchBounds | None = None
    ) -> NodeSearchResult:
        return await self._search.search_columns(request, bounds)

    @classmethod
    def search_cost(cls, field: SearchedField, last: LastSearch | None) -> SourceCost:
        """Names and columns alike read all of `system_schema` (D350)."""
        return "cheap" if field == "names" else "costly"

    @classmethod
    def action_types(cls) -> tuple[ActionType, ...]:
        return CASSANDRA_ACTION_TYPES

    async def available(self, node_id: str | None) -> list[Action[Any]]:
        return await self._actions.available(node_id)

    def action(self, name: str) -> Action[Any]:
        return self._actions.action(name)

    async def all_actions(self) -> list[Action[Any]]:
        return await self._actions.all_actions()

    async def create_grouping(self, name: str) -> str:
        """A keyspace of one replica, for what a copy or a load makes (D348)."""
        await create_keyspace(self._session, self._inspector, name)
        return database_id(name)

    async def drop_created(self, node_id: str) -> None:
        drop = self._actions.action(DropRelation.name)
        if not isinstance(drop, DropRelation):
            raise TypeError("drop_relation is not the drop this adapter registers")
        await drop.perform_on_set([node_id], {})

    async def table_design_options(self, node_id: str) -> TableDesignOptions:
        """What a keyspace will accept a designed table with (D117, D347)."""
        return await self._design.table_design_options(node_id)

    async def plan_table(self, request: TablePlanRequest) -> TablePlan:
        return await self._design.plan_table(request)

    def query_profile(self) -> QueryProfile:
        """What this source accepts as a complete statement (D62, D343)."""
        return self._query.profile()

    def prepare_query(self, text: str) -> PreparedScript:
        return self._query.prepare(text)

    def open_query(self, request: QueryRequest) -> CassandraExecution:
        return self._query.open(request)

    async def query_metadata(self, request: QueryMetadataRequest) -> QueryMetadata:
        return await self._metadata.metadata(request)

    async def generate_query(self, request: GenerateQueryRequest) -> GeneratedQuery:
        return await self._generation.generate(request)

    async def console_program(self) -> ConsoleProgram:
        """cqlsh in Cassandra's image, signed in from a file it writes (D344)."""
        return console_program(self._session.options)


@register(
    name="cassandra",
    title=N_("Cassandra"),
    category="sql",
    description=N_(
        "Apache Cassandra or ScyllaDB, over CQL. Browse keyspaces, tables and "
        "materialized views, and read rows a page at a time with filtering done "
        "by the server."
    ),
    options_schema=CassandraOptions,
    adapter_class=CassandraAdapter,
    # Two products, one type (D340): a card each, so ScyllaDB is found as
    # itself.
    faces=(
        CatalogFace(
            key="cassandra", title=N_("Apache Cassandra"), templates=("cassandra",)
        ),
        CatalogFace(key="scylladb", title=N_("ScyllaDB"), templates=("scylladb",)),
        # Keyspaces by its service-specific credentials over TLS; SigV4 is not
        # spoken (D510).
        CatalogFace(
            key="aws-keyspaces",
            title=N_("Amazon Keyspaces"),
            options={
                "host": "cassandra.us-east-1.amazonaws.com",
                "port": 9142,
                "tls_mode": "verify_full",
                "consistency": "LOCAL_QUORUM",
            },
            note=N_(
                "Put your region in the host. Sign in with service-specific credentials "
                "made for an IAM user under Security credentials. Keyspaces writes at "
                "LOCAL_QUORUM only, and keeps no materialized views, secondary indexes "
                "or server metrics."
            ),
            note_link="https://docs.aws.amazon.com/keyspaces/latest/devguide/programmatic.credentials.ssc.html",
        ),
    ),
)
def _build(options: CassandraOptions, context: AdapterContext) -> CassandraAdapter:
    return CassandraAdapter(options, context.pooling, context.tunnels)
