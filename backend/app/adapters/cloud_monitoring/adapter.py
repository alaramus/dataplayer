"""Cloud Monitoring as a source of metrics for dashboards (D500, D501).

The connection reports Google's own measures of the project — GKE nodes and
namespaces, Cloud SQL instances, BigQuery, Cloud Storage buckets — once its
owner switches reporting on, beside what agents and other connections report
(D128). Its catalog is one report of the readings a poll takes now.
"""

from collections.abc import Mapping
from typing import Any

import httpx
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.adapters.catalog import CatalogNode, ReportNode
from app.adapters.cloud import CloudAccess, account_field
from app.adapters.cloud_logging.options import PROJECT
from app.adapters.cloud_monitoring.readings import read_all
from app.adapters.content import NodeRepresentation
from app.adapters.fetch import FetchRequest, FetchResult
from app.adapters.google_rest import GoogleRest, Words
from app.adapters.layout import layout
from app.adapters.listed import listed_column, listed_page
from app.adapters.metrics import MetricPreset, MetricRecipe, MetricSample
from app.adapters.protocol import AdapterError, ConnectionCheckResult, NodeNotFound
from app.adapters.registry import AdapterContext, register
from app.adapters.words import worded_titles
from app.core.translation import N_, say

API = "https://monitoring.googleapis.com/v3"
NOW_ID = "now"
_TABLE = NodeRepresentation(kind="table", title=N_("View as table"))
COLUMNS = [
    listed_column("metric", "string"),
    listed_column("field", "string"),
    listed_column("of", "string"),
    listed_column("value", "number"),
    listed_column("unit", "string"),
]

WORDS = Words(
    timeout=N_("Cloud Monitoring did not answer in time"),
    network=N_("Cloud Monitoring could not be reached; check the network"),
    not_json=N_("Cloud Monitoring did not answer with JSON"),
    denied=N_("Google denied this; the account needs Monitoring Viewer on the project"),
    missing=N_("There is no such project, or it keeps no metrics"),
    bad_request=N_("Cloud Monitoring refused the request"),
    refused=N_("Cloud Monitoring refused the request"),
)


class CloudMonitoringOptions(BaseModel):
    """A Google Cloud account's token and the project whose metrics are read."""

    model_config = ConfigDict(extra="forbid", title=N_("A Google Cloud account"))

    account: str = account_field(
        "gcp",
        title=N_("Google Cloud account"),
        description=N_("Monitoring Viewer reads the project's metrics"),
    )
    project: str = Field(
        default="",
        max_length=100,
        title=N_("Project"),
        description=N_("Whose metrics are read; empty is the key file's project"),
        json_schema_extra=layout(),
    )

    @field_validator("project")
    @classmethod
    def _a_project(cls, value: str) -> str:
        value = value.strip()
        if value != "" and PROJECT.fullmatch(value) is None:
            raise ValueError(say('"{name}" is not a Google Cloud project id', name=value))
        return value


class CloudMonitoringAdapter:
    def __init__(
        self,
        options: CloudMonitoringOptions,
        context: AdapterContext,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._rest = GoogleRest(API, options.account, options.project, WORDS, _cloud(context), transport)

    def connection_string(self) -> str:
        return "https://monitoring.googleapis.com"

    @classmethod
    def draft_connection_string(cls, options: Mapping[str, Any]) -> str | None:
        return "https://monitoring.googleapis.com"

    async def check_connection(self) -> ConnectionCheckResult:
        try:
            project = await self._rest.project()
            await self._rest.call(
                "GET",
                f"/projects/{project}/metricDescriptors",
                params={"pageSize": 1, "filter": 'metric.type = starts_with("kubernetes.io")'},
            )
        except AdapterError as failure:
            return ConnectionCheckResult(ok=False, message=failure.message, error_kind=failure.error_kind)
        return ConnectionCheckResult(ok=True, message=say("Reads the metrics of {project}", project=project))

    async def metric_samples(self) -> list[MetricSample]:
        return await read_all(self._rest)

    @classmethod
    def metric_presets(cls) -> tuple[MetricPreset, ...]:
        return PRESETS

    async def list_children(self, node_id: str | None) -> list[CatalogNode]:
        if node_id is None or node_id == "":
            return [
                ReportNode(
                    id=NOW_ID,
                    name=say("Readings now"),
                    description=say("What a poll reads from Google now, before any dashboard keeps it"),
                    has_children=False,
                    representations=worded_titles([_TABLE]),
                )
            ]
        if node_id == NOW_ID:
            return []
        raise NodeNotFound(node_id)

    async def fetch(self, request: FetchRequest) -> FetchResult:
        if request.node_id != NOW_ID:
            raise NodeNotFound(request.node_id)
        rows: list[list[str | None]] = [
            [one.metric, one.field, one.label or None, repr(round(one.value, 6)), one.unit or None]
            for one in await read_all(self._rest)
        ]
        shown = listed_page(COLUMNS, rows, request.filters, request.sort)
        page = shown[request.offset : request.offset + request.limit]
        return FetchResult(columns=COLUMNS, rows=page, has_more=request.offset + request.limit < len(shown))

    async def aclose(self) -> None:
        await self._rest.aclose()


def _cloud(context: AdapterContext) -> CloudAccess | None:
    return context.cloud


PRESETS: tuple[MetricPreset, ...] = (
    MetricPreset(
        key="gcp-gke",
        name=N_("GKE nodes and namespaces"),
        description=N_(
            "CPU and memory of each node as a share of what it offers its pods, "
            "and CPU cores and memory used by each namespace, as Google measures them."
        ),
        recipes=(
            MetricRecipe("timeseries", N_("Node CPU, % of allocatable"), (0, 0, 6, 5), "gke_nodes", ("cpu",)),
            MetricRecipe("timeseries", N_("Node memory, % of allocatable"), (6, 0, 6, 5), "gke_nodes", ("memory",)),
            MetricRecipe("timeseries", N_("CPU cores by namespace"), (0, 5, 6, 5), "gke_namespaces", ("cpu",)),
            MetricRecipe("timeseries", N_("Memory by namespace"), (6, 5, 6, 5), "gke_namespaces", ("memory",)),
        ),
    ),
    MetricPreset(
        key="gcp-cloudsql",
        name=N_("Cloud SQL instances"),
        description=N_("CPU, memory and disk used, and connections, of each Cloud SQL instance."),
        recipes=(
            MetricRecipe("timeseries", N_("CPU, %"), (0, 0, 6, 5), "cloudsql", ("cpu",)),
            MetricRecipe("timeseries", N_("Memory, %"), (6, 0, 6, 5), "cloudsql", ("memory",)),
            MetricRecipe("timeseries", N_("Disk, %"), (0, 5, 6, 5), "cloudsql", ("disk",)),
            MetricRecipe("timeseries", N_("Connections"), (6, 5, 6, 5), "cloudsql", ("connections",)),
        ),
    ),
    MetricPreset(
        key="gcp-bigquery",
        name=N_("BigQuery from Cloud Monitoring"),
        description=N_("Queries in flight, slots allocated, and the bytes each dataset keeps."),
        recipes=(
            MetricRecipe("timeseries", N_("Queries in flight"), (0, 0, 6, 5), "bigquery", ("queries",)),
            MetricRecipe("timeseries", N_("Slots allocated"), (6, 0, 6, 5), "bigquery", ("slots",)),
            MetricRecipe("timeseries", N_("Bytes by dataset"), (0, 5, 12, 5), "bigquery_datasets", ("bytes",)),
        ),
    ),
    MetricPreset(
        key="gcp-storage",
        name=N_("Cloud Storage buckets"),
        description=N_(
            "Bytes and objects each bucket keeps, measured by Google once a day, "
            "and requests and bytes sent per second."
        ),
        recipes=(
            MetricRecipe("timeseries", N_("Bytes by bucket"), (0, 0, 6, 5), "gcs_buckets", ("bytes",)),
            MetricRecipe("timeseries", N_("Objects by bucket"), (6, 0, 6, 5), "gcs_buckets", ("objects",)),
            MetricRecipe("timeseries", N_("Requests per second"), (0, 5, 6, 5), "gcs_requests", ("requests",)),
            MetricRecipe("timeseries", N_("Bytes sent per second"), (6, 5, 6, 5), "gcs_requests", ("sent",)),
        ),
    ),
)


@register(
    name="cloud-monitoring",
    title=N_("Cloud Monitoring"),
    category="logs",
    description=N_(
        "Google's own measures of a project for your dashboards: CPU and memory of "
        "GKE nodes and namespaces, Cloud SQL instances, BigQuery and Cloud Storage "
        "buckets, beside what DataPlayer's agents and connections report. Signs in "
        "with a Google Cloud account; reading Google's built-in metrics costs nothing."
    ),
    options_schema=CloudMonitoringOptions,
    adapter_class=CloudMonitoringAdapter,
)
def _build(options: CloudMonitoringOptions, context: AdapterContext) -> CloudMonitoringAdapter:
    return CloudMonitoringAdapter(options, context)
