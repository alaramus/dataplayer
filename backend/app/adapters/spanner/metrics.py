"""What Spanner's instances are doing, read from Cloud Monitoring, for dashboards (D125, D534).

Spanner keeps its measures in Cloud Monitoring, asked with the account's own
token (the Monitoring Viewer role) for the newest point of each series of the
last ten minutes: CPU and storage per database, open sessions, queries a
minute, and each instance's processing units (*checked* on the free
instance). A database that is gone keeps a series for a while — `query_count`
with fresh zeros (*checked*) — so only the databases there now are reported.
The emulator keeps no measures, so it reports none.
"""

from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any

from app.adapters.metrics import MetricPreset, MetricRecipe, MetricSample
from app.adapters.protocol import AdapterError
from app.adapters.spanner.catalog import short_name
from app.adapters.spanner.session import SpannerSession
from app.core.translation import N_, say

MONITORING = "https://monitoring.googleapis.com/v3"
WINDOW = timedelta(minutes=10)
# A database's series counts while its newest point is this recent.
FRESH = timedelta(minutes=5)


def _instant(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def _value(point: dict[str, Any]) -> float:
    value = point.get("value") or {}
    for key in ("doubleValue", "int64Value"):
        if key in value:
            return float(value[key])
    return 0.0


def newest(series: list[dict[str, Any]], now: datetime) -> list[tuple[dict[str, str], str, float]]:
    """Each series' metric labels, instance and newest value, the stale left out."""
    found = []
    for one in series:
        points = one.get("points") or []
        if not points:
            continue
        point = points[0]
        if now - _instant(str((point.get("interval") or {}).get("endTime") or "1970-01-01T00:00:00Z")) > FRESH:
            continue
        labels = {str(key): str(value) for key, value in ((one.get("metric") or {}).get("labels") or {}).items()}
        instance = str(((one.get("resource") or {}).get("labels") or {}).get("instance_id") or "")
        found.append((labels, instance, _value(point)))
    return found


class SpannerMetrics:
    def __init__(self, session: SpannerSession) -> None:
        self._session = session

    async def _series(self, metric: str, now: datetime, instances: list[str]) -> list[tuple[dict[str, str], str, float]]:
        project = await self._session.project()
        place = " OR ".join(f'resource.labels.instance_id="{one}"' for one in instances)
        params = {
            "filter": f'metric.type="spanner.googleapis.com/{metric}" AND ({place})',
            "interval.startTime": (now - WINDOW).isoformat().replace("+00:00", "Z"),
            "interval.endTime": now.isoformat().replace("+00:00", "Z"),
        }
        series: list[dict[str, Any]] = []
        token: str | None = None
        while True:
            asked = {**params, **({"pageToken": token} if token else {})}
            try:
                answer = await self._session.call("GET", f"{MONITORING}/projects/{project}/timeSeries", params=asked)
            except AdapterError as refused:
                if refused.error_kind == "auth":
                    raise AdapterError(
                        "auth", say("Cloud Monitoring refused the account; it needs the Monitoring Viewer role")
                    ) from None
                raise
            series.extend(one for one in answer.get("timeSeries") or [] if isinstance(one, dict))
            token = str(answer.get("nextPageToken") or "") or None
            if token is None:
                return newest(series, now)

    async def metric_samples(self) -> list[MetricSample]:
        if self._session.emulated:
            return []
        instances = sorted(short_name(str(item.get("name") or "")) for item in await self._session.instances())
        if not instances:
            return []
        now = datetime.now(UTC)
        present: set[str] = set()
        for instance in instances:
            try:
                present |= {f"{instance}.{short_name(str(item.get('name') or ''))}" for item in await self._session.databases(instance)}
            except AdapterError:
                continue
        samples: list[MetricSample] = []
        cpu: dict[str, float] = defaultdict(float)
        for labels, instance, value in await self._series("instance/cpu/utilization", now, instances):
            cpu[instance] += value
            if f"{instance}.{labels.get('database', '')}" not in present:
                continue
            samples.append(MetricSample("cpu_by_database", "utilization", value * 100, label=f"{instance}.{labels.get('database', '')}", unit="%"))
        samples += [MetricSample("cpu", "utilization", value * 100, label=instance, unit="%") for instance, value in sorted(cpu.items())]
        storage: dict[str, float] = defaultdict(float)
        for labels, instance, value in await self._series("instance/storage/used_bytes", now, instances):
            storage[f"{instance}.{labels.get('database', '')}"] += value
        samples += [
            MetricSample("storage", "used", value, label=database, unit="B")
            for database, value in sorted(storage.items())
            if database in present
        ]
        for labels, instance, value in await self._series("instance/session_count", now, instances):
            if f"{instance}.{labels.get('database', '')}" not in present:
                continue
            samples.append(MetricSample("sessions", "open", value, label=f"{instance}.{labels.get('database', '')}"))
        queries: dict[str, float] = defaultdict(float)
        for labels, instance, value in await self._series("query_count", now, instances):
            queries[f"{instance}.{labels.get('database', '')}"] += value
        samples += [
            MetricSample("queries", "per_minute", value, label=database)
            for database, value in sorted(queries.items())
            if database in present
        ]
        for _, instance, value in await self._series("instance/processing_units", now, instances):
            samples.append(MetricSample("capacity", "processing_units", value, label=instance))
        return samples


PRESETS: tuple[MetricPreset, ...] = (
    MetricPreset(
        key="spanner-instances",
        name=N_("Spanner instances"),
        description=N_(
            "CPU of each instance and database, storage used, open sessions, queries a minute and "
            "processing units, as Cloud Monitoring keeps them for Spanner."
        ),
        recipes=(
            MetricRecipe("timeseries", N_("CPU by instance"), (0, 0, 6, 5), "cpu"),
            MetricRecipe("timeseries", N_("CPU by database"), (6, 0, 6, 5), "cpu_by_database"),
            MetricRecipe("timeseries", N_("Queries a minute"), (0, 5, 6, 5), "queries"),
            MetricRecipe("timeseries", N_("Open sessions"), (6, 5, 6, 5), "sessions"),
            MetricRecipe("timeseries", N_("Storage used"), (0, 10, 6, 5), "storage"),
            MetricRecipe("stat", N_("Processing units"), (6, 10, 4, 4), "capacity"),
        ),
    ),
)
