"""What a poll reads from CloudWatch, and how each becomes samples (D508).

Each reading is a metric of one namespace told apart by one dimension — an
instance, a database, a function, a cluster, a bucket, a table. ListMetrics,
which costs nothing, finds the series that have that dimension alone (beside
any the reading fixes, such as a bucket's storage type); one GetMetricData
for every reading at once reads the newest point of each. GetMetricData bills
per metric read, so a series is read only when ListMetrics found it, and a
reading takes at most `SERIES_AT_MOST`.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from app.adapters.aws_api import AwsApi
from app.adapters.metrics import MetricSample
from app.adapters.protocol import AdapterError

SERIES_AT_MOST = 50
# GetMetricData takes at most this many queries a call.
QUERIES_AT_MOST = 500


@dataclass(frozen=True)
class Reading:
    metric: str
    field: str
    namespace: str
    name: str
    stat: str
    # The dimension each series is told by.
    by: str
    # Seconds between points, and how far back the newest one is looked for.
    period: int
    minutes: int
    unit: str = ""
    # A sum over the period read as a rate per second.
    per_second: bool = False
    # Dimensions the series must also have, by value: a bucket's storage type.
    fixed: tuple[tuple[str, str], ...] = ()


_DAY = 24 * 60
READINGS: tuple[Reading, ...] = (
    Reading("ec2", "cpu", "AWS/EC2", "CPUUtilization", "Average", "InstanceId", 300, 20, "%"),
    Reading("ec2", "network_in", "AWS/EC2", "NetworkIn", "Sum", "InstanceId", 300, 20, "B/s", per_second=True),
    Reading("ec2", "network_out", "AWS/EC2", "NetworkOut", "Sum", "InstanceId", 300, 20, "B/s", per_second=True),
    Reading("rds", "cpu", "AWS/RDS", "CPUUtilization", "Average", "DBInstanceIdentifier", 60, 15, "%"),
    Reading("rds", "connections", "AWS/RDS", "DatabaseConnections", "Average", "DBInstanceIdentifier", 60, 15),
    Reading("rds", "free_memory", "AWS/RDS", "FreeableMemory", "Average", "DBInstanceIdentifier", 60, 15, "B"),
    Reading("rds", "free_storage", "AWS/RDS", "FreeStorageSpace", "Average", "DBInstanceIdentifier", 60, 15, "B"),
    Reading("lambda", "invocations", "AWS/Lambda", "Invocations", "Sum", "FunctionName", 60, 15, "/s", per_second=True),
    Reading("lambda", "errors", "AWS/Lambda", "Errors", "Sum", "FunctionName", 60, 15, "/s", per_second=True),
    Reading("lambda", "duration", "AWS/Lambda", "Duration", "Average", "FunctionName", 60, 15, "ms"),
    # Container Insights: only for a cluster that has it switched on.
    Reading("eks", "cpu", "ContainerInsights", "node_cpu_utilization", "Average", "ClusterName", 60, 15, "%"),
    Reading("eks", "memory", "ContainerInsights", "node_memory_utilization", "Average", "ClusterName", 60, 15, "%"),
    Reading("eks", "pods", "ContainerInsights", "cluster_number_of_running_pods", "Average", "ClusterName", 60, 15),
    # Measured by S3 once a day.
    Reading("s3", "bytes", "AWS/S3", "BucketSizeBytes", "Average", "BucketName", 86400, 3 * _DAY, "B",
            fixed=(("StorageType", "StandardStorage"),)),
    Reading("s3", "objects", "AWS/S3", "NumberOfObjects", "Average", "BucketName", 86400, 3 * _DAY,
            fixed=(("StorageType", "AllStorageTypes"),)),
    Reading("dynamodb", "read", "AWS/DynamoDB", "ConsumedReadCapacityUnits", "Sum", "TableName", 60, 15, "/s",
            per_second=True),
    Reading("dynamodb", "write", "AWS/DynamoDB", "ConsumedWriteCapacityUnits", "Sum", "TableName", 60, 15, "/s",
            per_second=True),
)


def _wanted(dimensions: list[dict[str, Any]], reading: Reading) -> str | None:
    """The series' label when it has the reading's dimension and only the ones it fixes."""
    found = {str(one.get("Name")): str(one.get("Value")) for one in dimensions}
    expected = {reading.by, *(name for name, _ in reading.fixed)}
    if set(found) != expected or any(found.get(name) != value for name, value in reading.fixed):
        return None
    return found[reading.by]


async def _series(api: AwsApi, reading: Reading) -> list[tuple[str, dict[str, Any]]]:
    """The metrics of a reading ListMetrics knows, with their labels."""
    found: list[tuple[str, dict[str, Any]]] = []
    token = ""
    params: dict[str, Any] = {
        "Namespace": reading.namespace,
        "MetricName": reading.name,
        "Dimensions": [{"Name": reading.by}, *({"Name": name, "Value": value} for name, value in reading.fixed)],
    }
    while len(found) < SERIES_AT_MOST:
        answer = await api.call("cloudwatch", "list_metrics", params | ({"NextToken": token} if token else {}))
        for metric in answer.get("Metrics") or []:
            label = _wanted(metric.get("Dimensions") or [], reading)
            if label is not None and all(label != one for one, _ in found):
                found.append((label, metric))
        token = str(answer.get("NextToken") or "")
        if not token:
            break
    return sorted(found[:SERIES_AT_MOST], key=lambda one: one[0])


async def read_all(api: AwsApi, now: datetime | None = None) -> list[MetricSample]:
    """Every reading at once; one AWS refuses leaves the others standing, and
    only a refusal of every one is the poll's failure."""
    moment = now or datetime.now(UTC)
    queries: list[tuple[Reading, str, dict[str, Any]]] = []
    failures: list[AdapterError] = []
    for reading in READINGS:
        try:
            series = await _series(api, reading)
        except AdapterError as failure:
            failures.append(failure)
            continue
        queries += [(reading, label, metric) for label, metric in series]
    if failures and len(failures) == len(READINGS):
        raise failures[0]
    samples: list[MetricSample] = []
    # One window per period and look-back, so each call asks one span.
    spans: dict[tuple[int, int], list[tuple[Reading, str, dict[str, Any]]]] = {}
    for one in queries:
        spans.setdefault((one[0].period, one[0].minutes), []).append(one)
    for (period, minutes), asked in sorted(spans.items()):
        for start in range(0, len(asked), QUERIES_AT_MOST):
            batch = asked[start : start + QUERIES_AT_MOST]
            answer = await api.call(
                "cloudwatch",
                "get_metric_data",
                {
                    "MetricDataQueries": [
                        {
                            "Id": f"q{number}",
                            "MetricStat": {"Metric": metric, "Period": period, "Stat": reading.stat},
                            "ReturnData": True,
                        }
                        for number, (reading, _, metric) in enumerate(batch)
                    ],
                    "StartTime": moment - timedelta(minutes=minutes),
                    # A period past now, so the one still filling is read too.
                    "EndTime": moment + timedelta(seconds=period),
                    "ScanBy": "TimestampDescending",
                },
            )
            values = {str(one.get("Id")): one.get("Values") or [] for one in answer.get("MetricDataResults") or []}
            for number, (reading, label, _) in enumerate(batch):
                points = values.get(f"q{number}") or []
                if not points:
                    continue
                value = float(points[0])
                if reading.per_second:
                    value /= reading.period
                samples.append(MetricSample(reading.metric, reading.field, value, label, reading.unit))
    return samples
