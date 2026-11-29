from collections.abc import AsyncIterator, Mapping
from typing import Any

import httpx

from app.adapters.actions import Action, ActionType
from app.adapters.bigquery.actions import BIGQUERY_ACTION_TYPES, BigqueryActions
from app.adapters.bigquery.catalog import BigqueryCatalog
from app.adapters.bigquery.columns import BigqueryColumns
from app.adapters.bigquery.design import BigqueryTableDesign
from app.adapters.bigquery.edits import BigqueryEdits, edit_refusal, handle_of
from app.adapters.bigquery.explain import BigqueryExplain
from app.adapters.bigquery.fetch import BigqueryFetch
from app.adapters.bigquery.loads import BigqueryLoads
from app.adapters.bigquery.metrics import PRESETS, BigqueryMetrics
from app.adapters.bigquery.options import BigqueryConnection, BigqueryOptions
from app.adapters.bigquery.query import BigqueryExecution, BigqueryQuery
from app.adapters.bigquery.relation import BigqueryRelation
from app.adapters.bigquery.search import BigquerySearch
from app.adapters.bigquery.session import BigquerySession
from app.adapters.bigquery.statements import format_text
from app.adapters.bigquery.types import quoted
from app.adapters.cache import CacheArea
from app.adapters.catalog import CatalogNode
from app.adapters.cloud import CloudAccess
from app.adapters.column_changes import (
    AddColumnRequest,
    ColumnChangeResult,
    ColumnDefaultRequest,
    ColumnNullabilityRequest,
    ColumnNullabilityResult,
    ColumnTypeChangeResult,
    ColumnTypeRequest,
    DropColumnRequest,
    RenameColumnRequest,
)
from app.adapters.content import ContentRequest, ContentResult
from app.adapters.export import ExportBatch, ExportRequest
from app.adapters.features import SourceFeatures
from app.adapters.fetch import FetchRequest, FetchResult
from app.adapters.metrics import MetricPreset, MetricSample
from app.adapters.protocol import ConnectionCheckResult
from app.adapters.query import (
    ExplainRequest,
    ExplainResult,
    GeneratedQuery,
    GenerateQueryRequest,
    PreparedScript,
    QueryCost,
    QueryCostRequest,
    QueryProfile,
    QueryRequest,
)
from app.adapters.registry import AdapterContext, CatalogFace, register
from app.adapters.relation import RelationModel, RelationModelsRequest
from app.adapters.relation_changes import (
    CreateRelationRequest,
    CreateRelationResult,
    NewRelationOptions,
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
from app.adapters.table_design import TableDesignOptions, TablePlan, TablePlanRequest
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
from app.core.translation import N_


class BigqueryAdapter:
    """Facade over a session and the capabilities built on it (D2b).

    Reading (D480–D484), the console (D485), structure (D486), reports,
    search, export and metrics (D487) and loads (D488) are modules composed
    here, and the registry reads each capability off the class.
    """

    def __init__(
        self,
        options: BigqueryConnection,
        cloud: CloudAccess | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._session = BigquerySession(options, cloud, transport)
        self._catalog = BigqueryCatalog(self._session)
        self._relation = BigqueryRelation(self._session)
        self._fetch = BigqueryFetch(self._session, self._relation)
        self._query = BigqueryQuery(self._session)
        self._explain = BigqueryExplain(self._session)
        self._columns = BigqueryColumns(self._relation)
        self._design = BigqueryTableDesign(self._session, self._catalog)
        self._actions = BigqueryActions(self._session, self._catalog)
        self._search = BigquerySearch(self._session, self._relation)
        self._metrics = BigqueryMetrics(self._session)
        self._loads = BigqueryLoads(self._session, self._catalog, self._relation)
        self._edits = BigqueryEdits(self._relation)

    @classmethod
    def cache_ttl(cls, area: CacheArea) -> float:
        """A paid read is not repeated for a page already on screen."""
        if area in {"metadata", "relation"}:
            return 300.0
        return 60.0 if area == "catalog" else 30.0

    @classmethod
    def draft_connection_string(cls, options: Mapping[str, Any]) -> str | None:
        project = options.get("project")
        return f"bigquery://{project}" if isinstance(project, str) and project else None

    def connection_string(self) -> str:
        return self._session.connection_string()

    async def check_connection(self) -> ConnectionCheckResult:
        return await self._session.check()

    async def source_features(self) -> SourceFeatures:
        return SourceFeatures(observed_at=get_datetime_utc(), server_version="BigQuery", features=[])

    async def list_children(self, node_id: str | None) -> list[CatalogNode]:
        return await self._catalog.list_children(node_id)

    async def path_to(self, node_id: str) -> list[CatalogNode]:
        return await self._catalog.path_to(node_id)

    async def fetch(self, request: FetchRequest) -> FetchResult:
        """Free by `tabledata.list`, or a query asked about first (D482, D484)."""
        return await self._fetch.fetch(request)

    def export_rows(self, request: ExportRequest) -> AsyncIterator[ExportBatch]:
        """Free pages when unfiltered, the grid's query otherwise (D487)."""
        return self._fetch.export_rows(request)

    async def search_nodes(self, request: NodeSearchRequest, bounds: SearchBounds | None = None) -> NodeSearchResult:
        return await self._search.search_nodes(request, bounds)

    async def search_columns(
        self, request: NodeSearchRequest, bounds: SearchBounds | None = None
    ) -> NodeSearchResult:
        return await self._search.search_columns(request, bounds)

    def enumerate_names(self, limit: int, bounds: SearchBounds) -> AsyncIterator[NameBatch]:
        return self._search.enumerate_names(limit, bounds)

    @classmethod
    def search_cost(cls, field: SearchedField, last: LastSearch | None) -> SourceCost:
        """Names are a call per dataset; columns are what this session described."""
        return "cheap" if field == "columns" else "costly"

    async def metric_samples(self) -> list[MetricSample]:
        return await self._metrics.metric_samples()

    @classmethod
    def metric_presets(cls) -> tuple[MetricPreset, ...]:
        return PRESETS

    async def relation_model(self, node_id: str) -> RelationModel:
        return await self._relation.relation_model(node_id)

    async def relation_models_for_nodes(self, request: RelationModelsRequest) -> list[RelationModel]:
        return await self._relation.relation_models_for_nodes(request.node_ids)

    async def node_summary(self, node_id: str) -> NodeSummary:
        return await self._relation.node_summary(node_id)

    async def read_content(self, request: ContentRequest) -> ContentResult:
        """The table's DDL, generated from `tables.get` (D481)."""
        return await self._relation.read_content(request)

    async def add_column(self, request: AddColumnRequest) -> ColumnChangeResult:
        return await self._columns.add_column(request)

    async def drop_column(self, request: DropColumnRequest) -> ColumnChangeResult:
        return await self._columns.drop_column(request)

    async def rename_column(self, request: RenameColumnRequest) -> ColumnChangeResult:
        return await self._columns.rename_column(request)

    async def change_column_default(self, request: ColumnDefaultRequest) -> ColumnChangeResult:
        return await self._columns.change_column_default(request)

    async def change_column_nullability(self, request: ColumnNullabilityRequest) -> ColumnNullabilityResult:
        """Only towards NULL: BigQuery does not make a column required later."""
        return await self._columns.change_column_nullability(request)

    async def change_column_type(self, request: ColumnTypeRequest) -> ColumnTypeChangeResult:
        """Only a widening, as BigQuery allows (D486)."""
        return await self._columns.change_column_type(request)

    async def new_relation_options(self, parent_node_id: str) -> NewRelationOptions:
        return await self._loads.new_relation_options(parent_node_id)

    async def create_relation(self, request: CreateRelationRequest) -> CreateRelationResult:
        """A table and its rows by one load job (D488)."""
        return await self._loads.create_relation(request)

    async def insert_rows(self, request: InsertRowsRequest) -> InsertRowsResult:
        """Rows appended by a load job, not by INSERT, which would bill (D488)."""
        return await self._loads.insert_rows(request)

    async def insert_row(self, request: InsertRowRequest) -> InsertRowResult:
        """One row by a load job; named by its key where the grid edits rows (D491)."""
        inserted = await self._loads.insert_row(request)
        facts = await self._relation.facts(request.node_id)
        if edit_refusal(self._session, facts) is not None:
            return inserted
        given = {item.column: item.value for item in request.values}
        row = [given.get(str(field.get("name"))) for field in facts.fields]
        return InsertRowResult(values=row, row_handle=handle_of(facts, row))

    async def update_cell(self, request: UpdateCellRequest) -> UpdateCellResult:
        """A paid UPDATE, where paid queries are allowed and a key is declared (D491)."""
        return await self._edits.update_cell(request)

    async def update_cells(self, request: UpdateCellsRequest) -> UpdateCellsResult:
        return await self._edits.update_cells(request)

    async def delete_rows(self, request: DeleteRowsRequest) -> DeleteRowsResult:
        return await self._edits.delete_rows(request)

    async def drop_created(self, node_id: str) -> None:
        await self._loads.drop_created(node_id)

    async def create_grouping(self, name: str) -> str:
        return await self._loads.create_grouping(name)

    @classmethod
    def action_types(cls) -> tuple[ActionType, ...]:
        return BIGQUERY_ACTION_TYPES

    async def available(self, node_id: str | None) -> list[Action[Any]]:
        return await self._actions.available(node_id)

    def action(self, name: str) -> Action[Any]:
        return self._actions.action(name)

    async def all_actions(self) -> list[Action[Any]]:
        return await self._actions.all_actions()

    async def table_design_options(self, node_id: str) -> TableDesignOptions:
        return await self._design.table_design_options(node_id)

    async def plan_table(self, request: TablePlanRequest) -> TablePlan:
        return await self._design.plan_table(request)

    def query_profile(self) -> QueryProfile:
        """GoogleSQL, `@name`, Read and Auto-commit (D485)."""
        return self._query.profile()

    def prepare_query(self, text: str) -> PreparedScript:
        return self._query.prepare(text)

    def open_query(self, request: QueryRequest) -> BigqueryExecution:
        return self._query.open(request)

    async def estimate_query(self, request: QueryCostRequest) -> QueryCost:
        """A run priced by free dry runs before it starts (D484)."""
        return await self._query.estimate(request)

    async def explain_query(self, request: ExplainRequest) -> ExplainResult:
        return await self._explain.explain(request)

    def format_query(self, text: str) -> str:
        return format_text(text)

    async def generate_query(self, request: GenerateQueryRequest) -> GeneratedQuery:
        """A statement about a table, its names quoted with backticks (D65).

        Named columns rather than `*`: BigQuery bills by the columns read.
        """
        facts = await self._relation.facts(request.node_id)
        names = ", ".join(quoted(str(field.get("name"))) for field in facts.fields)
        if request.kind == "name":
            return GeneratedQuery(text=facts.path)
        if request.kind == "columns":
            return GeneratedQuery(text=names)
        return GeneratedQuery(text=f"SELECT {names}\nFROM {facts.path}\nLIMIT 100")  # noqa: S608 - names are the table's own, quoted


@register(
    name="bigquery",
    title=N_("BigQuery"),
    category="sql",
    description=N_(
        "Google BigQuery over its REST API, signed in to with a Google Cloud account. "
        "Browse projects, datasets and tables, read a table's rows a page at a time "
        "and run GoogleSQL in a console, every query's cost said before it runs."
    ),
    options_schema=BigqueryOptions,
    adapter_class=BigqueryAdapter,
    faces=(
        CatalogFace(
            key="bigquery",
            title=N_("BigQuery"),
            note=N_(
                "Sign in with one of your Google Cloud accounts. Its IAM roles decide what it may do: "
                "BigQuery Data Viewer to read and Job User to query. Every query's cost is said before "
                "it runs, and the connection's ceiling is one Google itself enforces."
            ),
            note_link="https://cloud.google.com/bigquery/docs/access-control",
        ),
    ),
)
def _build(options: BigqueryConnection, context: AdapterContext) -> BigqueryAdapter:
    return BigqueryAdapter(options, context.cloud)
