"""Spanner's measures read from Cloud Monitoring (D534)."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest

from app.adapters.metrics import SupportsMetrics
from app.adapters.protocol import AdapterError
from app.adapters.resources import Pooling, ResourceStore
from app.adapters.spanner.adapter import SpannerAdapter
from app.adapters.spanner.metrics import newest
from app.adapters.spanner.options import SpannerEmulator
from app.adapters.spanner.session import SpannerSession

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)


def _series(database: str, value: dict[str, Any], minutes_ago: int, **labels: str) -> dict[str, Any]:
    moment = (NOW - timedelta(minutes=minutes_ago)).isoformat().replace("+00:00", "Z")
    return {
        "metric": {"labels": {"database": database, **labels}},
        "resource": {"labels": {"instance_id": "lab"}},
        "points": [{"interval": {"endTime": moment}, "value": value}],
    }


def test_the_newest_point_counts_and_a_gone_database_does_not() -> None:
    found = newest(
        [
            _series("live", {"doubleValue": 0.25}, 1),
            _series("gone", {"doubleValue": 0.9}, 13),
            _series("count", {"int64Value": "20"}, 0),
        ],
        NOW,
    )
    assert [(labels["database"], instance, value) for labels, instance, value in found] == [
        ("live", "lab", 0.25),
        ("count", "lab", 20.0),
    ]


def _adapter(handler: Any) -> SpannerAdapter:
    return SpannerAdapter(
        SpannerEmulator(endpoint="http://spanner.test", project="test", instance="lab"),
        pooling=Pooling(store=ResourceStore(max_entries=4, max_idle_seconds=600), connector_id=uuid.uuid4()),
        transport=httpx.MockTransport(handler),
    )


async def test_the_emulator_reports_nothing() -> None:
    adapter = _adapter(lambda request: httpx.Response(500))
    assert isinstance(adapter, SupportsMetrics)
    assert await adapter.metric_samples() == []
    assert [preset.key for preset in SpannerAdapter.metric_presets()] == ["spanner-instances"]


async def test_monitoring_readings_become_samples(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(SpannerSession, "emulated", property(lambda self: False))
    asked: list[str] = []
    now = datetime.now(UTC)

    def fresh(database: str, value: dict[str, Any], **labels: str) -> dict[str, Any]:
        moment = (now - timedelta(minutes=1)).isoformat().replace("+00:00", "Z")
        return {
            "metric": {"labels": {"database": database, **labels}},
            "resource": {"labels": {"instance_id": "lab"}},
            "points": [{"interval": {"endTime": moment}, "value": value}],
        }

    answers = {
        "instance/cpu/utilization": [fresh("a", {"doubleValue": 0.2}), fresh("b", {"doubleValue": 0.1})],
        "instance/storage/used_bytes": [fresh("a", {"int64Value": "10"}, storage_class="ssd"), fresh("a", {"int64Value": "5"}, storage_class="hdd")],
        "instance/session_count": [fresh("a", {"int64Value": "3"})],
        "query_count": [
            fresh("a", {"int64Value": "4"}, status="OK"),
            fresh("a", {"int64Value": "1"}, status="ERROR"),
            fresh("dropped", {"int64Value": "0"}, status="OK"),
        ],
        "instance/processing_units": [{**fresh("", {"int64Value": "100"}), "metric": {}}],
    }

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "monitoring.googleapis.com":
            metric = request.url.params["filter"].split('"')[1].removeprefix("spanner.googleapis.com/")
            asked.append(metric)
            return httpx.Response(200, json={"timeSeries": answers[metric]})
        if request.url.path.endswith("/databases"):
            return httpx.Response(200, json={"databases": [{"name": "x/a"}, {"name": "x/b"}]})
        return httpx.Response(200, json={"name": "projects/test/instances/lab"})

    samples = await _adapter(handler).metric_samples()
    by = {(sample.metric, sample.label): sample.value for sample in samples}
    assert by[("cpu", "lab")] == pytest.approx(30.0)
    assert by[("cpu_by_database", "lab.b")] == pytest.approx(10.0)
    assert by[("storage", "lab.a")] == 15.0 and by[("sessions", "lab.a")] == 3.0
    assert by[("queries", "lab.a")] == 5.0 and by[("capacity", "lab")] == 100.0
    assert ("queries", "lab.dropped") not in by
    assert asked == list(answers)


async def test_a_refused_monitoring_read_names_the_role(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(SpannerSession, "emulated", property(lambda self: False))

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "monitoring.googleapis.com":
            return httpx.Response(403, json={"error": {"code": 403, "message": "denied", "status": "PERMISSION_DENIED"}})
        return httpx.Response(200, json={"name": "projects/test/instances/lab"})

    with pytest.raises(AdapterError, match="Monitoring Viewer"):
        await _adapter(handler).metric_samples()
