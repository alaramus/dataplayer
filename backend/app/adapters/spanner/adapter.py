from collections.abc import AsyncIterator

import httpx

from app.adapters.cache import CacheArea
from app.adapters.catalog import CatalogNode
from app.adapters.cloud import CloudAccess
from app.adapters.content import ContentRequest, ContentResult
from app.adapters.export import ExportBatch, ExportRequest
from app.adapters.features import SourceFeatures
from app.adapters.fetch import FetchRequest, FetchResult
from app.adapters.protocol import ConnectionCheckResult
from app.adapters.registry import AdapterContext, CatalogFace, register
from app.adapters.relation import RelationModel, RelationModelsRequest
from app.adapters.resources import Pooling
from app.adapters.spanner.catalog import SpannerCatalog
from app.adapters.spanner.fetch import SpannerFetch
from app.adapters.spanner.options import SpannerConnection, SpannerOptions
from app.adapters.spanner.relation import SpannerRelation
from app.adapters.spanner.session import SpannerSession
from app.adapters.summary import NodeSummary
from app.core.schemas import get_datetime_utc
from app.core.translation import N_


class SpannerAdapter:
    """Facade over a session and the capabilities built on it (D2b).

    Reading (D527–D529) is composed here, and the registry reads each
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
        """The table's DDL as Spanner keeps it (D528)."""
        return await self._relation.read_content(request)


@register(
    name="spanner",
    title=N_("Spanner"),
    category="sql",
    description=N_(
        "Google Cloud Spanner over its REST API, signed in to with a Google Cloud account. "
        "Browse instances, databases and tables in GoogleSQL or PostgreSQL, read rows a page "
        "at a time and run statements in a console."
    ),
    options_schema=SpannerOptions,
    adapter_class=SpannerAdapter,
    faces=(
        CatalogFace(
            key="spanner",
            title=N_("Spanner"),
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
