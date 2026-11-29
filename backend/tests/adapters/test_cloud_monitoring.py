"""Cloud Monitoring as a source of metrics for dashboards (D500, D501), against
a fake of its API that answers as Google did on 2026-11-29."""

import uuid
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from app.adapters import registry
from app.adapters.cloud import IssuedSecret, SecretRequest
from app.adapters.cloud_monitoring.adapter import (
    CloudMonitoringAdapter,
    CloudMonitoringOptions,
)
from app.adapters.cloud_monitoring.readings import READINGS
from app.adapters.fetch import FetchRequest
from app.adapters.metrics import SupportsMetrics
from app.adapters.registry import AdapterContext

PROJECT = "orders-prod"


def _series(resource: dict[str, str], value: float, labels: dict[str, str] | None = None) -> dict[str, Any]:
    return {
        "resource": {"type": "x", "labels": resource},
        "metric": {"labels": labels or {}},
        "points": [
            {"interval": {"endTime": "2026-11-29T14:00:00Z"}, "value": {"doubleValue": value}},
            {"interval": {"endTime": "2026-11-29T13:59:00Z"}, "value": {"doubleValue": 999.0}},
        ],
    }


ANSWERS: dict[str, list[dict[str, Any]]] = {
    "kubernetes.io/node/cpu/allocatable_utilization": [_series({"node_name": "node-a"}, 0.25)],
    "kubernetes.io/node/memory/allocatable_utilization": [_series({"node_name": "node-a"}, 0.5)],
    "cloudsql.googleapis.com/database/cpu/utilization": [_series({"database_id": f"{PROJECT}:orders"}, 0.1)],
    # Two series for one reading without a grouping, as Google answered.
    "bigquery.googleapis.com/query/count": [_series({}, 2.0), _series({}, 3.0)],
    "bigquery.googleapis.com/storage/stored_bytes": [
        _series({"dataset_id": "sales"}, 4096.0),
        _series({"dataset_id": "_5d69ab9e"}, 82.0),
    ],
}


class FakeMonitoring:
    def __init__(self, refuse: set[str] | None = None) -> None:
        self.asked: list[dict[str, str]] = []
        self.refuse = refuse or set()

    def handle(self, request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer ya29.mon"
        query = {key: values[-1] for key, values in parse_qs(urlsplit(str(request.url)).query).items()}
        if request.url.path.endswith("/metricDescriptors"):
            return httpx.Response(200, json={"metricDescriptors": []})
        self.asked.append(query)
        metric = query["filter"].split('"')[1]
        if metric in self.refuse or "*" in self.refuse:
            return httpx.Response(403, json={"error": {"message": "secret project"}})
        return httpx.Response(200, json={"timeSeries": ANSWERS.get(metric, [])})


class _Cloud:
    async def issue(self, account_id: Any, kinds: tuple[str, ...], request: SecretRequest) -> IssuedSecret:
        return IssuedSecret(value="ya29.mon", expires_at=None, project=PROJECT)


def _adapter(fake: FakeMonitoring) -> CloudMonitoringAdapter:
    context = AdapterContext(home_dir=Path("."), cloud=_Cloud())  # type: ignore[arg-type]  # a stand-in that issues
    return CloudMonitoringAdapter(
        CloudMonitoringOptions(account=str(uuid.UUID(int=5))), context, httpx.MockTransport(fake.handle)
    )


async def test_a_poll_reads_the_newest_point_of_each_series_as_a_sample() -> None:
    samples = {(s.metric, s.field, s.label): s for s in await _adapter(FakeMonitoring()).metric_samples()}

    assert samples[("gke_nodes", "cpu", "node-a")].value == 25.0
    assert samples[("gke_nodes", "memory", "node-a")].unit == "%"
    assert samples[("cloudsql", "cpu", "orders")].value == pytest.approx(10.0), "the project is cut from the instance"
    assert samples[("bigquery", "queries", "")].value == 5.0, "two series of one label are summed"
    assert ("bigquery_datasets", "bytes", "sales") in samples
    assert not any(label.startswith("_") for _, _, label in samples), "hidden datasets are left out"


async def test_each_reading_asks_google_to_reduce_across_its_own_labels() -> None:
    fake = FakeMonitoring()

    await _adapter(fake).metric_samples()

    memory = next(q for q in fake.asked if "memory/allocatable" in q["filter"])
    assert memory["aggregation.crossSeriesReducer"] == "REDUCE_SUM"
    assert memory["aggregation.groupByFields"] == "resource.label.node_name"
    requests = next(q for q in fake.asked if "api/request_count" in q["filter"])
    assert requests["aggregation.perSeriesAligner"] == "ALIGN_RATE"
    assert len(fake.asked) == len(READINGS)


async def test_one_refused_reading_leaves_the_others_and_all_refused_is_a_failure() -> None:
    from app.adapters.protocol import AdapterError

    partly = await _adapter(FakeMonitoring({"kubernetes.io/node/cpu/allocatable_utilization"})).metric_samples()
    assert ("gke_nodes", "memory") in {(s.metric, s.field) for s in partly}
    assert ("gke_nodes", "cpu") not in {(s.metric, s.field) for s in partly}

    with pytest.raises(AdapterError, match="Monitoring Viewer"):
        await _adapter(FakeMonitoring({"*"})).metric_samples()


async def test_the_readings_now_are_a_report_sorted_and_filtered_here() -> None:
    adapter = _adapter(FakeMonitoring())

    nodes = await adapter.list_children(None)
    page = await adapter.fetch(
        FetchRequest(node_id="now", sort=[{"column": "value", "descending": True}], filters=[{"column": "metric", "op": "eq", "value": "gke_nodes"}])  # type: ignore[list-item]  # validated by pydantic
    )

    assert [node.id for node in nodes] == ["now"]
    assert [row[:3] for row in page.rows] == [["gke_nodes", "memory", "node-a"], ["gke_nodes", "cpu", "node-a"]]


def test_the_type_reports_metrics_and_offers_four_layouts() -> None:
    driver = registry.get("cloud-monitoring").adapter_class

    assert issubclass(driver, SupportsMetrics)
    presets = driver.metric_presets()  # type: ignore[attr-defined]  # SupportsMetrics
    metrics = {sample.metric for sample in READINGS}
    assert [preset.key for preset in presets] == ["gcp-gke", "gcp-cloudsql", "gcp-bigquery", "gcp-storage"]
    for preset in presets:
        for recipe in preset.recipes:
            assert recipe.metric in metrics, recipe.title
            assert all(any(r.metric == recipe.metric and r.field == f for r in READINGS) for f in recipe.fields or ())


async def test_a_check_names_the_project_and_a_refusal_names_the_role() -> None:
    assert "orders-prod" in (await _adapter(FakeMonitoring()).check_connection()).message

    def refuse(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json={"error": {"message": "secret project"}})

    context = AdapterContext(home_dir=Path("."), cloud=_Cloud())  # type: ignore[arg-type]  # a stand-in that issues
    adapter = CloudMonitoringAdapter(
        CloudMonitoringOptions(account=str(uuid.UUID(int=5))), context, httpx.MockTransport(refuse)
    )
    result = await adapter.check_connection()
    assert result.error_kind == "auth" and "Monitoring Viewer" in result.message
    assert "secret" not in result.message
