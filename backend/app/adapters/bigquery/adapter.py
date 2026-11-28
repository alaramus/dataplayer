from collections.abc import Mapping
from typing import Any

import httpx

from app.adapters.bigquery.catalog import BigqueryCatalog
from app.adapters.bigquery.fetch import BigqueryFetch
from app.adapters.bigquery.options import BigqueryConnection, BigqueryOptions
from app.adapters.bigquery.relation import BigqueryRelation
from app.adapters.bigquery.session import BigquerySession
from app.adapters.cache import CacheArea
from app.adapters.catalog import CatalogNode
from app.adapters.cloud import CloudAccess
from app.adapters.content import ContentRequest, ContentResult
from app.adapters.features import SourceFeatures
from app.adapters.fetch import FetchRequest, FetchResult
from app.adapters.protocol import ConnectionCheckResult
from app.adapters.registry import AdapterContext, CatalogFace, register
from app.adapters.relation import RelationModel, RelationModelsRequest
from app.adapters.summary import NodeSummary
from app.core.schemas import get_datetime_utc
from app.core.translation import N_


class BigqueryAdapter:
    """Facade over a session and the capabilities built on it (D2b).

    Read only in this slice (D480–D484): the console, structure, reports and
    copying arrive as modules composed here, and the registry reads each off
    the class.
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

    async def relation_model(self, node_id: str) -> RelationModel:
        return await self._relation.relation_model(node_id)

    async def relation_models_for_nodes(self, request: RelationModelsRequest) -> list[RelationModel]:
        return await self._relation.relation_models_for_nodes(request.node_ids)

    async def node_summary(self, node_id: str) -> NodeSummary:
        return await self._relation.node_summary(node_id)

    async def read_content(self, request: ContentRequest) -> ContentResult:
        """The table's DDL, generated from `tables.get` (D481)."""
        return await self._relation.read_content(request)


@register(
    name="bigquery",
    title=N_("BigQuery"),
    category="sql",
    description=N_(
        "Google BigQuery over its REST API, signed in to with a Google Cloud account. "
        "Browse projects, datasets and tables, and read a table's rows a page at a time: "
        "free when unfiltered, and a query whose cost is said before it runs otherwise."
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
