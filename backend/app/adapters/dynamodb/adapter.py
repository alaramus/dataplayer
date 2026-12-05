"""Amazon DynamoDB: a region's tables, their items as rows (D511–D513),
changed by their key (D514), PartiQL (D516).

A facade over the session and the capabilities built on it (D2b); what the
type cannot do it does not claim.
"""

from collections.abc import AsyncIterator, Mapping
from contextlib import AbstractAsyncContextManager
from typing import Any

from app.adapters.actions import Action, ActionType
from app.adapters.aws_api import AwsApi
from app.adapters.cache import CacheArea
from app.adapters.catalog import CatalogNode
from app.adapters.content import ContentRequest, ContentResult
from app.adapters.documents import (
    DocumentChanged,
    DocumentChangeRequest,
    DocumentInserted,
    DocumentInsertRequest,
    DocumentsPage,
    DocumentsRequest,
)
from app.adapters.dynamodb.actions import DYNAMODB_ACTION_TYPES, DynamodbActions
from app.adapters.dynamodb.catalog import DynamodbCatalog
from app.adapters.dynamodb.console import console_program
from app.adapters.dynamodb.content import DynamodbContent
from app.adapters.dynamodb.documents import DynamodbDocuments
from app.adapters.dynamodb.fetch import DynamodbFetch
from app.adapters.dynamodb.metrics import PRESETS as METRIC_PRESETS
from app.adapters.dynamodb.metrics import DynamodbMetrics
from app.adapters.dynamodb.options import DynamodbOptions
from app.adapters.dynamodb.query import DynamodbExecution, DynamodbQuery
from app.adapters.dynamodb.relation import DynamodbRelation
from app.adapters.dynamodb.reports import in_section, report_for, report_page
from app.adapters.dynamodb.samples import DynamodbSamples
from app.adapters.dynamodb.search import DynamodbExport, DynamodbSearch
from app.adapters.dynamodb.session import DynamodbSession, draft_endpoint
from app.adapters.dynamodb.table_copy import DIALECT, DynamodbTableCopy
from app.adapters.dynamodb.tables import DynamodbTables
from app.adapters.dynamodb.update import DynamodbUpdate
from app.adapters.export import ExportBatch, ExportRequest
from app.adapters.features import SourceFeatures
from app.adapters.fetch import FetchRequest, FetchResult
from app.adapters.metrics import MetricPreset, MetricSample
from app.adapters.protocol import AdapterError, ConnectionCheckResult, NodeNotFound
from app.adapters.query import (
    GeneratedQuery,
    GenerateQueryRequest,
    PreparedScript,
    QueryProfile,
    QueryRequest,
)
from app.adapters.registry import AdapterContext, CatalogFace, register
from app.adapters.relation import RelationModel, RelationModelsRequest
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
from app.adapters.terminal import ConsoleProgram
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


class DynamodbAdapter:
    def __init__(self, options: DynamodbOptions, context: AdapterContext, api: AwsApi | None = None) -> None:
        self._session = DynamodbSession(options, context.cloud, api)
        self._tables = DynamodbTables(self._session)
        self._catalog = DynamodbCatalog(self._tables)
        self._relation = DynamodbRelation(self._tables)
        self._fetch = DynamodbFetch(self._session, self._relation)
        self._content = DynamodbContent(self._session, self._relation)
        self._query = DynamodbQuery(self._session, self._relation)
        self._update = DynamodbUpdate(self._session, self._relation)
        self._documents = DynamodbDocuments(self._relation, self._fetch, self._update, self._session.call)
        self._actions = DynamodbActions(self._session, self._tables)
        self._search = DynamodbSearch(self._tables)
        self._metrics = DynamodbMetrics(self._session, self._tables)
        self._samples = DynamodbSamples(self._session, self._tables)
        self._export = DynamodbExport(self._session, self._tables, self._fetch)
        self._table_copy = DynamodbTableCopy(self._session, self._tables)

    # Tables copied with their key, indexes and capacity (D182, D522).
    table_copy_dialect = DIALECT

    @property
    def table_copy_database(self) -> str:
        return self._table_copy.table_copy_database

    async def describe_for_copy(self, node_ids: list[str]) -> list[CopiedTable]:
        return await self._table_copy.describe_for_copy(node_ids)

    async def free_table_names(self, place_node_id: str, wanted: list[str]) -> list[str]:
        return await self._table_copy.free_table_names(place_node_id, wanted)

    async def copied_node_id(self, place_node_id: str, name: str) -> str:
        del place_node_id  # A table lives in the region itself.
        return name

    async def plan_table_copy(self, request: TableCopyRequest) -> TableCopyPlan:
        return await self._table_copy.plan_table_copy(request)

    def reading_tables(self) -> AbstractAsyncContextManager[TableRows]:
        return self._table_copy.reading_tables()

    async def carry_table_copy(self, request: TableCopyRequest, rows_of: RowsOf, arrived: Arrived) -> None:
        await self._table_copy.carry_table_copy(request, rows_of, arrived)

    @classmethod
    def cache_ttl(cls, area: CacheArea) -> float:
        """A table's shape changes rarely; its items are read fresh."""
        if area in {"metadata", "relation"}:
            return 60.0
        return 30.0 if area == "catalog" else 5.0

    def connection_string(self) -> str:
        return self._session.connection_string()

    @classmethod
    def draft_connection_string(cls, options: Mapping[str, Any]) -> str | None:
        return draft_endpoint(options)

    async def check_connection(self) -> ConnectionCheckResult:
        try:
            await self._session.call("list_tables", {"Limit": 1})
            region = await self._session.region()
        except AdapterError as failure:
            return ConnectionCheckResult(ok=False, message=failure.message, error_kind=failure.error_kind)
        if self._session.local:
            return ConnectionCheckResult(ok=True, message=say("DynamoDB Local answers at this address"))
        return ConnectionCheckResult(ok=True, message=say("Reads the tables of {region}", region=region))

    async def source_features(self) -> SourceFeatures:
        version = "DynamoDB Local" if self._session.local else "Amazon DynamoDB"
        return SourceFeatures(observed_at=get_datetime_utc(), server_version=version, features=[])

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
            return await report_page(self._session, self._tables, report, request)
        if in_section(request.node_id):
            raise NodeNotFound(request.node_id)
        return await self._fetch.fetch(request)

    async def relation_model(self, node_id: str) -> RelationModel:
        return await self._relation.relation_model(node_id)

    async def relation_models_for_nodes(self, request: RelationModelsRequest) -> list[RelationModel]:
        return await self._relation.relation_models_for_nodes(request.node_ids)

    async def node_summary(self, node_id: str) -> NodeSummary:
        return await self._content.node_summary(node_id)

    async def read_content(self, request: ContentRequest) -> ContentResult:
        return await self._content.read_content(request)

    def query_profile(self) -> QueryProfile:
        return self._query.profile()

    def prepare_query(self, text: str) -> PreparedScript:
        """PartiQL classed by its first word; a write runs alone (D516)."""
        return self._query.prepare(text)

    def open_query(self, request: QueryRequest) -> DynamodbExecution:
        return self._query.open(request)

    async def console_program(self) -> ConsoleProgram:
        """The AWS CLI in Amazon's image, signed in for this connection (D521)."""
        return await console_program(self._session)

    async def generate_query(self, request: GenerateQueryRequest) -> GeneratedQuery:
        """A table as PartiQL, its Scan said in a comment above it (D520)."""
        return await self._query.generate(request)

    async def read_documents(self, request: DocumentsRequest) -> DocumentsPage:
        """Items whole, in DynamoDB's own JSON (D519)."""
        return await self._documents.read_documents(request)

    async def insert_document(self, request: DocumentInsertRequest) -> DocumentInserted:
        return await self._documents.insert_document(request)

    async def change_document(self, request: DocumentChangeRequest) -> DocumentChanged:
        return await self._documents.change_document(request)

    async def update_cell(self, request: UpdateCellRequest) -> UpdateCellResult:
        """One attribute of one item, if it is still the item read (D514)."""
        return await self._update.update_cell(request)

    async def update_cells(self, request: UpdateCellsRequest) -> UpdateCellsResult:
        return await self._update.update_cells(request)

    async def insert_row(self, request: InsertRowRequest) -> InsertRowResult:
        return await self._update.insert_row(request)

    async def insert_rows(self, request: InsertRowsRequest) -> InsertRowsResult:
        return await self._update.insert_rows(request)

    async def delete_rows(self, request: DeleteRowsRequest) -> DeleteRowsResult:
        return await self._update.delete_rows(request)

    @classmethod
    def action_types(cls) -> tuple[ActionType, ...]:
        return DYNAMODB_ACTION_TYPES

    async def available(self, node_id: str | None) -> list[Action[Any]]:
        """Tables, global indexes and TTL, each previewed as its request (D515)."""
        return await self._actions.available(node_id)

    def action(self, name: str) -> Action[Any]:
        return self._actions.action(name)

    async def all_actions(self) -> list[Action[Any]]:
        return await self._actions.all_actions()

    def export_rows(self, request: ExportRequest) -> AsyncIterator[ExportBatch]:
        """Every item of a read, walked to its end (D517)."""
        return self._export.export_rows(request)

    def enumerate_names(self, limit: int, bounds: SearchBounds) -> AsyncIterator[NameBatch]:
        return self._search.enumerate_names(limit, bounds)

    async def search_nodes(self, request: NodeSearchRequest, bounds: SearchBounds | None = None) -> NodeSearchResult:
        return await self._search.search_nodes(request, bounds)

    @classmethod
    def search_cost(cls, field: SearchedField, last: LastSearch | None) -> SourceCost:
        """Names are one listing; attributes are not searched (D517)."""
        return "cheap" if field == "names" else "costly"

    async def metric_samples(self) -> list[MetricSample]:
        """Each table's items and size; with an account, capacity from CloudWatch (D518)."""
        return await self._metrics.metric_samples()

    @classmethod
    def metric_presets(cls) -> tuple[MetricPreset, ...]:
        return METRIC_PRESETS

    async def install_sample_data(self) -> str:
        """The lab of a DynamoDB Local started here (D518)."""
        return await self._samples.install_sample_data()

    async def aclose(self) -> None:
        return None


@register(
    name="dynamodb",
    title=N_("Amazon DynamoDB"),
    category="keyvalue",
    description=N_(
        "The tables of an AWS region, or of DynamoDB Local. Read items as rows, "
        "their attributes found from the items themselves, by Query when a filter "
        "names the key and by Scan otherwise, with what each page cost."
    ),
    options_schema=DynamodbOptions,
    adapter_class=DynamodbAdapter,
    faces=(
        CatalogFace(
            key="dynamodb",
            title=N_("Amazon DynamoDB"),
            templates=("dynamodb",),
            note=N_(
                "A Scan reads the whole table and bills read capacity for every item it "
                "reads; a filter on the partition key reads by Query instead. DynamoDB "
                "Local needs no account: choose it under Authentication."
            ),
            note_link="https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/Introduction.html",
        ),
    ),
)
def _build(options: DynamodbOptions, context: AdapterContext) -> DynamodbAdapter:
    return DynamodbAdapter(options, context)
