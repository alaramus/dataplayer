"""What a DynamoDB connection reports for dashboards (D128, D518).

Each table's items and size from DescribeTable, which bills nothing — AWS
refreshes both about every six hours, DynamoDB Local at once. With an AWS
account, also the read and write capacity each table consumed and the
requests it throttled in the last minutes, from CloudWatch's GetMetricData,
as CloudWatch Metrics' DynamoDB layout reads them (D508). CloudWatch refusing
leaves the table readings standing.
"""

from datetime import UTC, datetime, timedelta
from typing import Any

from app.adapters.dynamodb.session import DynamodbSession
from app.adapters.dynamodb.tables import DynamodbTables
from app.adapters.metrics import MetricPreset, MetricRecipe, MetricSample
from app.adapters.protocol import AdapterError
from app.core.translation import N_

# Tables a poll reads at most: each is a DescribeTable.
TABLES_AT_MOST = 50
# One minute's sum, looked for in the last fifteen.
PERIOD = 60
MINUTES = 15
_CONSUMED = (
    ("read", "ConsumedReadCapacityUnits", "/s"),
    ("write", "ConsumedWriteCapacityUnits", "/s"),
    ("throttled", "ThrottledRequests", "/s"),
)


class DynamodbMetrics:
    def __init__(self, session: DynamodbSession, tables: DynamodbTables) -> None:
        self._session = session
        self._tables = tables

    async def metric_samples(self) -> list[MetricSample]:
        names = (await self._tables.names())[:TABLES_AT_MOST]
        samples: list[MetricSample] = []
        for name in names:
            facts = await self._tables.facts(name, sample=False)
            if facts is None:
                continue
            samples.append(MetricSample("table", "items", float(facts.item_count or 0), label=name))
            samples.append(MetricSample("table", "size", float(facts.size_bytes or 0), label=name, unit="B"))
        samples.append(MetricSample("region", "tables", float(len(names))))
        if not self._session.local and names:
            try:
                samples += await self._consumed(names)
            except AdapterError:
                pass
        return samples

    async def _consumed(self, names: list[str], now: datetime | None = None) -> list[MetricSample]:
        moment = now or datetime.now(UTC)
        asked: list[tuple[str, str, str]] = [(field, metric, name) for name in names for field, metric, _ in _CONSUMED]
        queries: list[dict[str, Any]] = [
            {
                "Id": f"q{number}",
                "MetricStat": {
                    "Metric": {
                        "Namespace": "AWS/DynamoDB",
                        "MetricName": metric,
                        "Dimensions": [{"Name": "TableName", "Value": name}],
                    },
                    "Period": PERIOD,
                    "Stat": "Sum",
                },
                "ReturnData": True,
            }
            for number, (_, metric, name) in enumerate(asked)
        ]
        answer = await self._session.api.call(
            "cloudwatch",
            "get_metric_data",
            {
                "MetricDataQueries": queries,
                "StartTime": moment - timedelta(minutes=MINUTES),
                "EndTime": moment + timedelta(seconds=PERIOD),
                "ScanBy": "TimestampDescending",
            },
        )
        values = {str(one.get("Id")): one.get("Values") or [] for one in answer.get("MetricDataResults") or []}
        found: list[MetricSample] = []
        for number, (field, _, name) in enumerate(asked):
            points = values.get(f"q{number}") or []
            if points:
                found.append(MetricSample("capacity", field, float(points[0]) / PERIOD, label=name, unit="/s"))
        return found


PRESETS: tuple[MetricPreset, ...] = (
    MetricPreset(
        key="dynamodb-tables",
        name=N_("DynamoDB tables"),
        description=N_(
            "Items and size of each table; with an AWS account, read and write capacity "
            "consumed and requests throttled, from CloudWatch."
        ),
        recipes=(
            MetricRecipe("timeseries", N_("Items"), (0, 0, 6, 5), "table", ("items",)),
            MetricRecipe("timeseries", N_("Table size"), (6, 0, 6, 5), "table", ("size",)),
            MetricRecipe("timeseries", N_("Reads per second"), (0, 5, 6, 5), "capacity", ("read",)),
            MetricRecipe("timeseries", N_("Writes per second"), (6, 5, 6, 5), "capacity", ("write",)),
            MetricRecipe("timeseries", N_("Throttled requests per second"), (0, 10, 6, 5), "capacity", ("throttled",)),
            MetricRecipe("stat", N_("Tables"), (6, 10, 3, 5), "region", ("tables",)),
        ),
    ),
)
