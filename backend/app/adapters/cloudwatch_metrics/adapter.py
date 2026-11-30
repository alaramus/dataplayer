"""CloudWatch Metrics as a source of metrics for dashboards (D508).

The connection reports Amazon's own measures of a region — EC2 instances, RDS
databases, Lambda functions, EKS clusters with Container Insights, S3 buckets
and DynamoDB tables — once its owner switches reporting on, beside what agents
and other connections report (D128). Its catalog is one report of the
readings a poll takes now.
"""

from collections.abc import Mapping
from typing import Any

from pydantic import BaseModel, ConfigDict

from app.adapters.aws_api import AwsApi, Words
from app.adapters.catalog import CatalogNode, ReportNode
from app.adapters.cloud import account_field
from app.adapters.cloud.signin import region_field
from app.adapters.cloudwatch_metrics.readings import read_all
from app.adapters.content import NodeRepresentation
from app.adapters.fetch import FetchRequest, FetchResult
from app.adapters.listed import listed_column, listed_page
from app.adapters.metrics import MetricPreset, MetricRecipe, MetricSample
from app.adapters.protocol import AdapterError, ConnectionCheckResult, NodeNotFound
from app.adapters.registry import AdapterContext, CatalogFace, register
from app.adapters.words import worded_titles
from app.core.translation import N_, say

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
    denied=N_("AWS denied this; the account needs CloudWatchReadOnlyAccess"),
    missing=N_("CloudWatch has no such metric in this region"),
    bad_request=N_("CloudWatch refused the request"),
    refused=N_("CloudWatch refused the request"),
)


class CloudwatchMetricsOptions(BaseModel):
    """An AWS account's keys and the region whose metrics are read."""

    model_config = ConfigDict(extra="forbid", title=N_("An AWS account"))

    account: str = account_field(
        "aws",
        title=N_("AWS account"),
        description=N_("CloudWatchReadOnlyAccess reads the region's metrics"),
    )
    region: str = region_field()


class CloudwatchMetricsAdapter:
    def __init__(
        self, options: CloudwatchMetricsOptions, context: AdapterContext, api: AwsApi | None = None
    ) -> None:
        self._api = api or AwsApi(options.account, options.region, WORDS, context.cloud)

    def connection_string(self) -> str:
        return "https://monitoring.amazonaws.com"

    @classmethod
    def draft_connection_string(cls, options: Mapping[str, Any]) -> str | None:
        return "https://monitoring.amazonaws.com"

    async def check_connection(self) -> ConnectionCheckResult:
        try:
            await self._api.call("cloudwatch", "list_metrics", {"Namespace": "AWS/EC2", "MetricName": "CPUUtilization"})
            region = await self._api.region()
        except AdapterError as failure:
            return ConnectionCheckResult(ok=False, message=failure.message, error_kind=failure.error_kind)
        return ConnectionCheckResult(ok=True, message=say("Reads the metrics of {region}", region=region))

    async def metric_samples(self) -> list[MetricSample]:
        return await read_all(self._api)

    @classmethod
    def metric_presets(cls) -> tuple[MetricPreset, ...]:
        return PRESETS

    async def list_children(self, node_id: str | None) -> list[CatalogNode]:
        if node_id is None or node_id == "":
            return [
                ReportNode(
                    id=NOW_ID,
                    name=say("Readings now"),
                    description=say("What a poll reads from AWS now, before any dashboard keeps it"),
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
            for one in await read_all(self._api)
        ]
        shown = listed_page(COLUMNS, rows, request.filters, request.sort)
        page = shown[request.offset : request.offset + request.limit]
        return FetchResult(columns=COLUMNS, rows=page, has_more=request.offset + request.limit < len(shown))

    async def aclose(self) -> None:
        return None


PRESETS: tuple[MetricPreset, ...] = (
    MetricPreset(
        key="aws-ec2",
        name=N_("EC2 instances"),
        description=N_("CPU of each instance, and the bytes it receives and sends per second."),
        recipes=(
            MetricRecipe("timeseries", N_("CPU, %"), (0, 0, 12, 5), "ec2", ("cpu",)),
            MetricRecipe("timeseries", N_("Bytes in per second"), (0, 5, 6, 5), "ec2", ("network_in",)),
            MetricRecipe("timeseries", N_("Bytes out per second"), (6, 5, 6, 5), "ec2", ("network_out",)),
        ),
    ),
    MetricPreset(
        key="aws-rds",
        name=N_("RDS databases"),
        description=N_("CPU, connections, free memory and free storage of each RDS or Aurora instance."),
        recipes=(
            MetricRecipe("timeseries", N_("CPU, %"), (0, 0, 6, 5), "rds", ("cpu",)),
            MetricRecipe("timeseries", N_("Connections"), (6, 0, 6, 5), "rds", ("connections",)),
            MetricRecipe("timeseries", N_("Free memory"), (0, 5, 6, 5), "rds", ("free_memory",)),
            MetricRecipe("timeseries", N_("Free storage"), (6, 5, 6, 5), "rds", ("free_storage",)),
        ),
    ),
    MetricPreset(
        key="aws-lambda",
        name=N_("Lambda functions"),
        description=N_("Invocations and errors per second, and the mean duration, of each function."),
        recipes=(
            MetricRecipe("timeseries", N_("Invocations per second"), (0, 0, 6, 5), "lambda", ("invocations",)),
            MetricRecipe("timeseries", N_("Errors per second"), (6, 0, 6, 5), "lambda", ("errors",)),
            MetricRecipe("timeseries", N_("Duration, ms"), (0, 5, 12, 5), "lambda", ("duration",)),
        ),
    ),
    MetricPreset(
        key="aws-eks",
        name=N_("EKS clusters"),
        description=N_(
            "CPU and memory of each cluster's nodes and its running pods, from "
            "Container Insights, which has to be switched on for the cluster."
        ),
        recipes=(
            MetricRecipe("timeseries", N_("Node CPU, %"), (0, 0, 6, 5), "eks", ("cpu",)),
            MetricRecipe("timeseries", N_("Node memory, %"), (6, 0, 6, 5), "eks", ("memory",)),
            MetricRecipe("timeseries", N_("Running pods"), (0, 5, 12, 5), "eks", ("pods",)),
        ),
    ),
    MetricPreset(
        key="aws-s3",
        name=N_("S3 buckets"),
        description=N_("Bytes in standard storage and objects each bucket keeps, measured by S3 once a day."),
        recipes=(
            MetricRecipe("timeseries", N_("Bytes by bucket"), (0, 0, 6, 5), "s3", ("bytes",)),
            MetricRecipe("timeseries", N_("Objects by bucket"), (6, 0, 6, 5), "s3", ("objects",)),
        ),
    ),
    MetricPreset(
        key="aws-dynamodb",
        name=N_("DynamoDB tables"),
        description=N_("Read and write capacity units each table consumes per second."),
        recipes=(
            MetricRecipe("timeseries", N_("Reads per second"), (0, 0, 6, 5), "dynamodb", ("read",)),
            MetricRecipe("timeseries", N_("Writes per second"), (6, 0, 6, 5), "dynamodb", ("write",)),
        ),
    ),
)


@register(
    name="cloudwatch-metrics",
    title=N_("CloudWatch Metrics"),
    category="logs",
    description=N_(
        "Amazon's own measures of a region for your dashboards: EC2 instances, RDS "
        "and Aurora databases, Lambda functions, EKS clusters, S3 buckets and "
        "DynamoDB tables, beside what DataPlayer's agents and connections report. "
        "Signs in with an AWS account."
    ),
    options_schema=CloudwatchMetricsOptions,
    adapter_class=CloudwatchMetricsAdapter,
    faces=(
        CatalogFace(
            key="cloudwatch-metrics",
            title=N_("CloudWatch Metrics"),
            note=N_(
                "Finding the metrics costs nothing; reading them with GetMetricData is "
                "billed per metric read, so every poll of a large region costs a little."
            ),
            note_link="https://aws.amazon.com/cloudwatch/pricing/",
        ),
    ),
)
def _build(options: CloudwatchMetricsOptions, context: AdapterContext) -> CloudwatchMetricsAdapter:
    return CloudwatchMetricsAdapter(options, context)
