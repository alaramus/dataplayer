from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager
from typing import Any

import httpx

from app.adapters.actions import Action, ActionOffers, ActionType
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
)
from app.adapters.constraints import (
    ConstraintDropped,
    CreateConstraintRequest,
    CreateConstraintResult,
    DropConstraintRequest,
)
from app.adapters.content import ContentRequest, ContentResult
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
    ExplainRequest,
    ExplainResult,
    GeneratedQuery,
    GenerateQueryRequest,
    PreparedScript,
    QueryMetadata,
    QueryMetadataRequest,
    QueryProfile,
    QueryRehearsal,
    QueryRequest,
    TransactionContext,
)
from app.adapters.references import (
    ArrivingReference,
    FollowReferenceRequest,
    ReferenceTarget,
)
from app.adapters.registry import AdapterContext, CatalogFace, register
from app.adapters.relation import RelationModel, RelationModelsRequest
from app.adapters.relation_changes import (
    CreateRelationRequest,
    CreateRelationResult,
    NewRelationOptions,
)
from app.adapters.resources import Pooling
from app.adapters.row_cards import (
    CardLayout,
    laid_out,
)
from app.adapters.search import (
    NameBatch,
    NodeSearchRequest,
    NodeSearchResult,
    SearchBounds,
)
from app.adapters.spanner.actions import SPANNER_ACTION_TYPES, SpannerActions
from app.adapters.spanner.catalog import SpannerCatalog
from app.adapters.spanner.columns import SpannerStructure
from app.adapters.spanner.design import SpannerTableDesign
from app.adapters.spanner.edits import SpannerEdits
from app.adapters.spanner.explain import SpannerExplain
from app.adapters.spanner.fetch import SpannerFetch
from app.adapters.spanner.ids import in_backups, in_schedules
from app.adapters.spanner.metrics import PRESETS, SpannerMetrics
from app.adapters.spanner.new_tables import SpannerNewTables
from app.adapters.spanner.options import SpannerConnection, SpannerOptions
from app.adapters.spanner.query import (
    SpannerExecution,
    SpannerQuery,
    SpannerTransaction,
)
from app.adapters.spanner.references import SpannerReferences
from app.adapters.spanner.relation import SpannerRelation
from app.adapters.spanner.reports import report_for
from app.adapters.spanner.samples import SpannerSamples
from app.adapters.spanner.search import SpannerSearch
from app.adapters.spanner.session import SpannerSession
from app.adapters.spanner.statements import prepare
from app.adapters.spanner.table_copy import DIALECT, SpannerTableCopy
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


class SpannerAdapter:
    """Facade over a session and the capabilities built on it (D2b).

    Reading (D527–D529), row edits and references (D530), the console (D531)
    structure (D532), reports, search and catalog actions (D533) are
    composed here with copying tables and metrics (D534), and the registry reads each
    capability off the class.
    """

    def __init__(
        self,
        options: SpannerConnection,
        cloud: CloudAccess | None = None,
        pooling: Pooling | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._session = SpannerSession(options, cloud, pooling, transport)
        self._catalog = SpannerCatalog(self._session)
        self._relation = SpannerRelation(self._session)
        self._fetch = SpannerFetch(self._session, self._relation)
        self._query = SpannerQuery(self._session)
        self._explain = SpannerExplain(self._session)
        self._edits = SpannerEdits(self._session, self._relation)
        self._references = SpannerReferences(self._session, self._catalog, self._relation)
        self._structure = SpannerStructure(self._session, self._relation)
        self._design = SpannerTableDesign(self._session, self._catalog, self._relation)
        self._actions = SpannerActions(self._session, self._catalog, self._relation)
        self._search = SpannerSearch(self._session)
        self._new_tables = SpannerNewTables(self._session, self._catalog)
        self._table_copy = SpannerTableCopy(self._session, self._relation)
        self._metrics = SpannerMetrics(self._session)
        self._samples = SpannerSamples(self._session)

    @property
    def session(self) -> SpannerSession:
        return self._session

    @classmethod
    def cache_ttl(cls, area: CacheArea) -> float:
        if area in {"metadata", "relation"}:
            return 60.0
        return 30.0 if area == "catalog" else 10.0

    async def aclose(self) -> None:
        await self._session.aclose()

    async def check_connection(self) -> ConnectionCheckResult:
        return await self._session.check()

    async def source_features(self) -> SourceFeatures:
        server = "Spanner emulator" if self._session.emulated else "Spanner"
        return SourceFeatures(observed_at=get_datetime_utc(), server_version=server, features=[])

    async def list_children(self, node_id: str | None) -> list[CatalogNode]:
        return await self._catalog.list_children(node_id)

    async def path_to(self, node_id: str) -> list[CatalogNode]:
        return await self._catalog.path_to(node_id)

    def row_card(self, node_id: str) -> CardLayout | None:
        report = report_for(node_id)
        return laid_out(report.card, report.title) if report is not None else None

    async def fetch(self, request: FetchRequest) -> FetchResult:
        return await self._fetch.fetch(request)

    def export_rows(self, request: ExportRequest) -> AsyncIterator[ExportBatch]:
        return self._fetch.export_rows(request)

    async def relation_model(self, node_id: str) -> RelationModel:
        return await self._relation.relation_model(node_id)

    async def relation_models_for_nodes(self, request: RelationModelsRequest) -> list[RelationModel]:
        return await self._relation.relation_models_for_nodes(request.node_ids)

    async def node_summary(self, node_id: str) -> NodeSummary:
        return await self._relation.node_summary(node_id)

    async def read_content(self, request: ContentRequest) -> ContentResult:
        """A table's DDL as Spanner keeps it (D528), or a backup's view and JSON (D540)."""
        kept = in_backups(request.node_id)
        if kept is not None and kept.backup is not None:
            return await self._catalog.backups.read_content(kept.instance, kept.backup, request)
        planned = in_schedules(request.node_id)
        if planned is not None and planned.database is not None and planned.schedule is not None:
            return await self._catalog.schedules.read_content(planned.instance, planned.database, planned.schedule, request)
        return await self._relation.read_content(request)


    async def update_cell(self, request: UpdateCellRequest) -> UpdateCellResult:
        """A row named by its key, changed if it still holds what the page showed (D530)."""
        return await self._edits.update_cell(request)

    async def update_cells(self, request: UpdateCellsRequest) -> UpdateCellsResult:
        return await self._edits.update_cells(request)

    async def insert_row(self, request: InsertRowRequest) -> InsertRowResult:
        return await self._edits.insert_row(request)

    async def insert_rows(self, request: InsertRowsRequest) -> InsertRowsResult:
        return await self._edits.insert_rows(request)

    async def delete_rows(self, request: DeleteRowsRequest) -> DeleteRowsResult:
        return await self._edits.delete_rows(request)

    async def follow_reference(self, request: FollowReferenceRequest) -> ReferenceTarget:
        return await self._references.follow_reference(request)

    async def arriving_references(self, node_id: str) -> list[ArrivingReference]:
        return await self._references.arriving_references(node_id)

    async def add_column(self, request: AddColumnRequest) -> ColumnChangeResult:
        return await self._structure.add_column(request)

    async def drop_column(self, request: DropColumnRequest) -> ColumnChangeResult:
        return await self._structure.drop_column(request)

    async def change_column_default(self, request: ColumnDefaultRequest) -> ColumnChangeResult:
        return await self._structure.change_column_default(request)

    async def change_column_nullability(self, request: ColumnNullabilityRequest) -> ColumnNullabilityResult:
        """NULLs counted first; GoogleSQL restates the whole column (D532)."""
        return await self._structure.change_column_nullability(request)

    async def change_column_type(self, request: ColumnTypeRequest) -> ColumnTypeChangeResult:
        """Only between text and bytes, or a length, as Spanner allows (D532)."""
        return await self._structure.change_column_type(request)

    async def create_index(self, request: CreateIndexRequest) -> CreateIndexResult:
        return await self._structure.create_index(request)

    async def drop_index(self, request: DropIndexRequest) -> IndexDropped:
        return await self._structure.drop_index(request)

    async def create_constraint(self, request: CreateConstraintRequest) -> CreateConstraintResult:
        return await self._structure.create_constraint(request)

    async def drop_constraint(self, request: DropConstraintRequest) -> ConstraintDropped:
        return await self._structure.drop_constraint(request)

    async def table_design_options(self, node_id: str) -> TableDesignOptions:
        return await self._design.table_design_options(node_id)

    async def plan_table(self, request: TablePlanRequest) -> TablePlan:
        return await self._design.plan_table(request)

    async def search_nodes(self, request: NodeSearchRequest, bounds: SearchBounds | None = None) -> NodeSearchResult:
        return await self._search.search_nodes(request, bounds)

    async def search_columns(self, request: NodeSearchRequest, bounds: SearchBounds | None = None) -> NodeSearchResult:
        return await self._search.search_columns(request, bounds)

    def enumerate_names(self, limit: int, bounds: SearchBounds) -> AsyncIterator[NameBatch]:
        return self._search.enumerate_names(limit, bounds)

    async def new_relation_options(self, parent_node_id: str) -> NewRelationOptions:
        return await self._new_tables.new_relation_options(parent_node_id)

    async def create_relation(self, request: CreateRelationRequest) -> CreateRelationResult:
        """A table keyed by its first column, with its rows, or neither (D533)."""
        return await self._new_tables.create_relation(request)

    async def install_sample_data(self) -> str:
        """The lab of a Spanner emulator started here (D534)."""
        return await self._samples.install_sample_data()

    async def metric_samples(self) -> list[MetricSample]:
        """Cloud Monitoring's newest readings of the instances (D534)."""
        return await self._metrics.metric_samples()

    @classmethod
    def metric_presets(cls) -> tuple[MetricPreset, ...]:
        return PRESETS

    table_copy_dialect = DIALECT

    @property
    def table_copy_database(self) -> str:
        return self._table_copy.table_copy_database

    async def describe_for_copy(self, node_ids: list[str]) -> list[CopiedTable]:
        """Tables in no dialect, so either dialect can make them (D534)."""
        return await self._table_copy.describe_for_copy(node_ids)

    async def free_table_names(self, place_node_id: str, wanted: list[str]) -> list[str]:
        return await self._table_copy.free_table_names(place_node_id, wanted)

    async def copied_node_id(self, place_node_id: str, name: str) -> str:
        return await self._table_copy.copied_node_id(place_node_id, name)

    async def plan_table_copy(self, request: TableCopyRequest) -> TableCopyPlan:
        return await self._table_copy.plan_table_copy(request)

    def reading_tables(self) -> AbstractAsyncContextManager[TableRows]:
        return self._table_copy.reading_tables()

    async def carry_table_copy(self, request: TableCopyRequest, rows_of: RowsOf, arrived: Arrived) -> None:
        await self._table_copy.carry_table_copy(request, rows_of, arrived)

    @classmethod
    def action_types(cls) -> tuple[ActionType, ...]:
        return SPANNER_ACTION_TYPES

    async def action_offers(self, node_id: str | None) -> ActionOffers:
        return await self._actions.action_offers(node_id)

    async def available(self, node_id: str | None) -> list[Action[Any]]:
        return await self._actions.available(node_id)

    def action(self, name: str) -> Action[Any]:
        return self._actions.action(name)

    async def all_actions(self) -> list[Action[Any]]:
        return await self._actions.all_actions()

    def query_profile(self) -> QueryProfile:
        """Either dialect, `@name` in both, Read, Auto-commit and a held transaction (D531)."""
        return self._query.profile()

    def prepare_query(self, text: str) -> PreparedScript:
        return prepare(text)

    def open_query(self, request: QueryRequest) -> SpannerExecution:
        return self._query.open(request)

    async def begin_transaction(self, context: TransactionContext) -> SpannerTransaction:
        return await self._query.begin(context)

    async def rehearse_query(self, request: QueryRequest) -> QueryRehearsal:
        return await self._query.rehearse(request)

    async def explain_query(self, request: ExplainRequest) -> ExplainResult:
        return await self._explain.explain(request)

    async def query_metadata(self, request: QueryMetadataRequest) -> QueryMetadata:
        return await self._explain.metadata(request)

    async def generate_query(self, request: GenerateQueryRequest) -> GeneratedQuery:
        """A statement about a table in its database's dialect (D65)."""
        facts = await self._relation.facts(request.node_id)
        quote = facts.dialect.quote
        names = ", ".join(quote(column.name) for column in facts.columns if column.type.readable)
        if request.kind == "name":
            return GeneratedQuery(text=facts.path)
        if request.kind == "columns":
            return GeneratedQuery(text=names)
        return GeneratedQuery(text=f"SELECT {names}\nFROM {facts.path}\nLIMIT 100")  # noqa: S608 - names are the table's own, quoted


@register(
    name="spanner",
    title=N_("Spanner"),
    category="sql",
    description=N_(
        "Google Cloud Spanner over its REST API, signed in to with a Google Cloud account. "
        "Browse instances, databases and tables in GoogleSQL or PostgreSQL, read rows a page "
        "at a time, run statements in a console, change rows and structure, and copy tables."
    ),
    options_schema=SpannerOptions,
    adapter_class=SpannerAdapter,
    faces=(
        CatalogFace(
            key="spanner",
            title=N_("Spanner"),
            templates=("spanner",),
            note=N_(
                "Sign in with one of your Google Cloud accounts. Its IAM roles decide what it may do: "
                "Cloud Spanner Database Reader to read, Database User to change rows, Database Admin "
                "to change structure."
            ),
            note_link="https://cloud.google.com/spanner/docs/iam",
        ),
    ),
)
def _build(options: SpannerConnection, context: AdapterContext) -> SpannerAdapter:
    return SpannerAdapter(options, context.cloud, context.pooling)
