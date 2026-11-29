"""What a poll reads from Cloud Monitoring, and how each becomes samples (D500).

Each reading is one `timeSeries.list`: a Google metric aligned over a period,
reduced across its own labels (a node's memory is evictable and not, a
bucket's requests are by method) to one series per node, database, dataset
or bucket, whose newest point is the sample. Google's ratios are drawn as
percent; its counts are read as rates per second, which Google computes.
"""

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from app.adapters.google_rest import GoogleRest
from app.adapters.metrics import MetricSample
from app.adapters.protocol import AdapterError

# Series one reading takes at most: a project with more nodes or buckets than
# this shows the first ones Google lists.
SERIES_AT_MOST = 200


@dataclass(frozen=True)
class Reading:
    metric: str
    field: str
    google: str
    aligner: str
    # Summed or averaged across the metric's own labels.
    reducer: str
    # The resource label each series is told by; empty for one series.
    by: str
    # How far back the newest point is looked for.
    minutes: int
    unit: str = ""
    scale: float = 1.0


READINGS: tuple[Reading, ...] = (
    Reading("gke_nodes", "cpu", "kubernetes.io/node/cpu/allocatable_utilization",
            "ALIGN_MEAN", "REDUCE_MEAN", "node_name", 10, "%", 100.0),
    Reading("gke_nodes", "memory", "kubernetes.io/node/memory/allocatable_utilization",
            "ALIGN_MEAN", "REDUCE_SUM", "node_name", 10, "%", 100.0),
    Reading("gke_namespaces", "cpu", "kubernetes.io/container/cpu/core_usage_time",
            "ALIGN_RATE", "REDUCE_SUM", "namespace_name", 10, "cores"),
    Reading("gke_namespaces", "memory", "kubernetes.io/container/memory/used_bytes",
            "ALIGN_MEAN", "REDUCE_SUM", "namespace_name", 10, "B"),
    Reading("cloudsql", "cpu", "cloudsql.googleapis.com/database/cpu/utilization",
            "ALIGN_MEAN", "REDUCE_MEAN", "database_id", 15, "%", 100.0),
    Reading("cloudsql", "memory", "cloudsql.googleapis.com/database/memory/utilization",
            "ALIGN_MEAN", "REDUCE_MEAN", "database_id", 15, "%", 100.0),
    Reading("cloudsql", "disk", "cloudsql.googleapis.com/database/disk/utilization",
            "ALIGN_MEAN", "REDUCE_MEAN", "database_id", 15, "%", 100.0),
    Reading("cloudsql", "connections", "cloudsql.googleapis.com/database/network/connections",
            "ALIGN_MEAN", "REDUCE_SUM", "database_id", 15),
    Reading("bigquery", "queries", "bigquery.googleapis.com/query/count",
            "ALIGN_MEAN", "REDUCE_SUM", "", 15),
    Reading("bigquery", "slots", "bigquery.googleapis.com/slots/allocated",
            "ALIGN_MEAN", "REDUCE_SUM", "", 15),
    Reading("bigquery_datasets", "bytes", "bigquery.googleapis.com/storage/stored_bytes",
            "ALIGN_MEAN", "REDUCE_SUM", "dataset_id", 2 * 24 * 60, "B"),
    Reading("gcs_buckets", "bytes", "storage.googleapis.com/storage/total_bytes",
            "ALIGN_MEAN", "REDUCE_SUM", "bucket_name", 2 * 24 * 60, "B"),
    Reading("gcs_buckets", "objects", "storage.googleapis.com/storage/object_count",
            "ALIGN_MEAN", "REDUCE_SUM", "bucket_name", 2 * 24 * 60),
    Reading("gcs_requests", "requests", "storage.googleapis.com/api/request_count",
            "ALIGN_RATE", "REDUCE_SUM", "bucket_name", 30, "/s"),
    Reading("gcs_requests", "sent", "storage.googleapis.com/network/sent_bytes_count",
            "ALIGN_RATE", "REDUCE_SUM", "bucket_name", 30, "B/s"),
)


def _z(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def _value(point: dict[str, Any]) -> float | None:
    value = point.get("value") or {}
    for key in ("doubleValue", "int64Value"):
        if key in value:
            try:
                return float(value[key])
            except (TypeError, ValueError):
                return None
    return None


def _label(series: dict[str, Any], by: str) -> str:
    if not by:
        return ""
    found = str((series.get("resource") or {}).get("labels", {}).get(by, ""))
    # A Cloud SQL instance is `project:instance`; the project is the connection's.
    return found.split(":", 1)[-1]


async def read(rest: GoogleRest, reading: Reading, now: datetime | None = None) -> list[MetricSample]:
    project = await rest.project()
    moment = now or datetime.now(UTC)
    period = "60s" if reading.minutes <= 60 else "3600s"
    params: dict[str, Any] = {
        "filter": f'metric.type = "{reading.google}"',
        "interval.startTime": _z(moment - timedelta(minutes=reading.minutes)),
        "interval.endTime": _z(moment),
        "aggregation.alignmentPeriod": period,
        "aggregation.perSeriesAligner": reading.aligner,
        "aggregation.crossSeriesReducer": reading.reducer,
        "pageSize": SERIES_AT_MOST,
    }
    if reading.by:
        params["aggregation.groupByFields"] = f"resource.label.{reading.by}"
    answer = await rest.call("GET", f"/projects/{project}/timeSeries", params=params)
    # Google may still answer several series for one label (BigQuery's query
    # count, one per location): they are combined here as the reducer would,
    # since the store keeps one series per metric, field and label.
    found: dict[str, list[float]] = {}
    for series in answer.get("timeSeries") or []:
        points = series.get("points") or []
        label = _label(series, reading.by)
        # BigQuery's hidden datasets hold query results, not tables anybody made.
        if not points or (reading.metric == "bigquery_datasets" and label.startswith("_")):
            continue
        value = _value(points[0])
        if value is not None:
            found.setdefault(label, []).append(value * reading.scale)
    combine = sum if reading.reducer == "REDUCE_SUM" else (lambda values: sum(values) / len(values))
    return [
        MetricSample(reading.metric, reading.field, float(combine(values)), label, reading.unit)
        for label, values in sorted(found.items())
    ]


async def read_all(rest: GoogleRest, now: datetime | None = None) -> list[MetricSample]:
    """Every reading at once; one Google refuses leaves the others standing,
    and only a refusal of every one is the poll's failure."""
    answers = await asyncio.gather(*(read(rest, one, now) for one in READINGS), return_exceptions=True)
    samples: list[MetricSample] = []
    failures: list[AdapterError] = []
    for answer in answers:
        if isinstance(answer, AdapterError):
            failures.append(answer)
        elif isinstance(answer, BaseException):
            raise answer
        else:
            samples += answer
    if failures and len(failures) == len(READINGS):
        raise failures[0]
    return samples
