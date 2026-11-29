"""Cloud Logging as a read-only source (D497–D499), against a fake of its API."""

import json
import uuid
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.adapters.cloud import IssuedSecret, SecretRequest
from app.adapters.cloud_logging.adapter import CloudLoggingAdapter
from app.adapters.cloud_logging.entries import quoted
from app.adapters.cloud_logging.options import CloudLoggingOptions
from app.adapters.fetch import FetchRequest
from app.adapters.registry import AdapterContext

PROJECT = "orders-prod"
ACCOUNT = str(uuid.UUID(int=3))
ACTIVITY = f"projects/{PROJECT}/logs/cloudaudit.googleapis.com%2Factivity"
STDERR = f"projects/{PROJECT}/logs/stderr"


def _entry(n: int, log: str = STDERR, **more: Any) -> dict[str, Any]:
    return {
        "insertId": f"id-{n}",
        "logName": log,
        "timestamp": f"2026-11-29T10:{n // 60:02d}:{n % 60:02d}Z",
        "severity": "INFO",
        "resource": {"type": "k8s_container", "labels": {"pod_name": f"pod-{n}"}},
        "textPayload": f"line {n}",
        **more,
    }


class FakeLogging:
    """Answers `logs.list` and `entries:list`, a page short now and then as
    Google does, and keeps every filter it was asked."""

    def __init__(self, entries: list[dict[str, Any]]) -> None:
        self.entries = entries
        self.asked: list[dict[str, Any]] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer ya29.log"
        if request.url.path.endswith("/logs"):
            return httpx.Response(200, json={"logNames": sorted({e["logName"] for e in self.entries})})
        body = json.loads(request.content)
        self.asked.append(body)
        if "NOPE" in body["filter"]:
            return httpx.Response(400, json={"error": {"message": "secret project name"}})
        ordered = sorted(self.entries, key=lambda e: e["timestamp"], reverse=body["orderBy"].endswith("desc"))
        start = int(body.get("pageToken") or 0)
        # Google may answer a page short of what was asked, with a token.
        size = max(1, body["pageSize"] - (1 if start % 2 else 0))
        page = ordered[start : start + size]
        answer: dict[str, Any] = {"entries": page}
        if start + size < len(ordered):
            answer["nextPageToken"] = str(start + size)
        return httpx.Response(200, json=answer)


class _Cloud:
    async def issue(self, account_id: Any, kinds: tuple[str, ...], request: SecretRequest) -> IssuedSecret:
        return IssuedSecret(value="ya29.log", expires_at=None, project=PROJECT)


def _adapter(fake: FakeLogging) -> CloudLoggingAdapter:
    context = AdapterContext(home_dir=Path("."), cloud=_Cloud())  # type: ignore[arg-type]  # a stand-in that issues
    return CloudLoggingAdapter(
        CloudLoggingOptions(account=ACCOUNT), context, httpx.MockTransport(fake.handle)
    )


@pytest.fixture
def fake() -> FakeLogging:
    lines = [_entry(n) for n in range(30)]
    audit = _entry(
        99,
        ACTIVITY,
        textPayload=None,
        protoPayload={
            "serviceName": "storage.googleapis.com",
            "methodName": "storage.buckets.delete",
            "resourceName": "projects/_/buckets/old",
            "authenticationInfo": {"principalEmail": "ann@example.com"},
            "requestMetadata": {"callerIp": "10.0.0.1"},
            "status": {"code": 7},
        },
    )
    del audit["textPayload"]
    return FakeLogging([*lines, audit])


async def test_the_catalog_is_entries_the_audit_log_and_every_log(fake: FakeLogging) -> None:
    adapter = _adapter(fake)

    top = await adapter.list_children(None)
    logs = await adapter.list_children("logs")

    assert [node.id for node in top] == ["entries", "audit", "logs"]
    assert [node.name for node in logs] == ["cloudaudit.googleapis.com/activity", "stderr"]


async def test_entries_are_rows_newest_first_and_page_by_kept_tokens(fake: FakeLogging) -> None:
    adapter = _adapter(fake)

    first = await adapter.fetch(FetchRequest(node_id="entries", limit=10))
    third = await adapter.fetch(FetchRequest(node_id="entries", limit=10, offset=20))
    oldest = await adapter.fetch(
        FetchRequest(node_id="entries", limit=3, sort=[{"column": "timestamp", "descending": False}])  # type: ignore[list-item]  # validated by pydantic
    )

    assert [row[9] for row in first.rows] == ["id-99", *[f"id-{n}" for n in range(29, 20, -1)]]
    # The audit entry is the newest, so the third page holds 10 down to 1.
    assert [row[9] for row in third.rows] == [f"id-{n}" for n in range(10, 0, -1)] and third.has_more
    assert [row[9] for row in oldest.rows] == ["id-0", "id-1", "id-2"]
    assert first.rows[1][2] == "stderr" and first.rows[1][5] == "line 29"


async def test_a_deep_page_walks_from_the_nearest_token_kept(fake: FakeLogging) -> None:
    adapter = _adapter(fake)
    await adapter.fetch(FetchRequest(node_id="entries", limit=5))
    fake.asked.clear()

    await adapter.fetch(FetchRequest(node_id="entries", limit=5, offset=5))

    assert fake.asked[0].get("pageToken"), "the second page starts from the token the first one left"


async def test_filters_are_said_in_logging_s_language_with_values_quoted(fake: FakeLogging) -> None:
    adapter = _adapter(fake)

    await adapter.fetch(
        FetchRequest(
            node_id="entries",
            filters=[  # type: ignore[list-item]  # validated by pydantic
                {"column": "severity", "op": "gte", "value": "warning"},
                {"column": "timestamp", "op": "gte", "value": "2026-11-29T10:00:00"},
                {"column": "message", "op": "contains", "value": 'say "hi" \\ bye'},
                {"column": "resource_type", "op": "in", "values": ["k8s_container", "gce_instance"]},
            ],
        )
    )

    said = fake.asked[-1]["filter"]
    assert "(severity >= WARNING)" in said
    assert '(timestamp >= "2026-11-29T10:00:00Z")' in said
    assert 'textPayload:"say \\"hi\\" \\\\ bye"' in said
    assert '(resource.type = "k8s_container" OR resource.type = "gce_instance")' in said


@pytest.mark.parametrize(
    ("filter_", "words"),
    [
        ({"column": "severity", "op": "eq", "value": "LOUD"}, "severity is one of"),
        ({"column": "payload", "op": "contains", "value": "x"}, "cannot be filtered"),
        ({"column": "timestamp", "op": "gte", "value": "yesterday"}, "date and time"),
    ],
)
async def test_a_filter_outside_the_closed_set_is_refused_before_google_is_asked(
    fake: FakeLogging, filter_: dict[str, str], words: str
) -> None:
    with pytest.raises(ValueError, match=words):
        await _adapter(fake).fetch(FetchRequest(node_id="entries", filters=[filter_]))  # type: ignore[list-item]  # validated by pydantic
    assert fake.asked == []


async def test_only_time_sorts_and_pages_stop_ten_thousand_deep(fake: FakeLogging) -> None:
    adapter = _adapter(fake)

    with pytest.raises(ValueError, match="Only time"):
        await adapter.fetch(FetchRequest(node_id="entries", sort=[{"column": "severity"}]))  # type: ignore[list-item]  # validated by pydantic
    with pytest.raises(ValueError, match="10000"):
        await adapter.fetch(FetchRequest(node_id="entries", limit=100, offset=9950))


async def test_the_audit_log_is_a_table_of_who_did_what(fake: FakeLogging) -> None:
    page = await _adapter(fake).fetch(
        FetchRequest(node_id="audit", filters=[{"column": "principal", "op": "eq", "value": "ann@example.com"}])  # type: ignore[list-item]  # validated by pydantic
    )

    assert [col.name for col in page.columns][:9] == [
        "timestamp", "severity", "audit_log", "principal", "service", "method", "resource_name", "caller_ip", "status_code",
    ]
    assert page.rows[0][2:9] == [
        "activity", "ann@example.com", "storage.googleapis.com", "storage.buckets.delete",
        "projects/_/buckets/old", "10.0.0.1", "7",
    ]
    said = fake.asked[-1]["filter"]
    assert "cloudaudit.googleapis.com%2Factivity" in said and "data_access" in said
    assert 'protoPayload.authenticationInfo.principalEmail = "ann@example.com"' in said


async def test_one_log_reads_that_log_and_no_other(fake: FakeLogging) -> None:
    adapter = _adapter(fake)
    node = next(node for node in await adapter.list_children("logs") if node.name == "stderr")

    await adapter.fetch(FetchRequest(node_id=node.id, limit=2))

    assert f'logName = "{STDERR}"' in fake.asked[-1]["filter"]


async def test_a_refusal_names_no_project_and_says_what_is_missing() -> None:
    def refuse(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json={"error": {"message": "secret-project denied"}})

    context = AdapterContext(home_dir=Path("."), cloud=_Cloud())  # type: ignore[arg-type]  # a stand-in that issues
    adapter = CloudLoggingAdapter(CloudLoggingOptions(account=ACCOUNT), context, httpx.MockTransport(refuse))

    result = await adapter.check_connection()

    assert result.error_kind == "auth" and "Logs Viewer" in result.message
    assert "secret-project" not in result.message


def test_a_value_is_one_string_literal() -> None:
    assert quoted('a"b\\c') == '"a\\"b\\\\c"'


def test_the_form_holds_a_project_id() -> None:
    with pytest.raises(ValueError, match="project id"):
        CloudLoggingOptions(account=ACCOUNT, project="Not One")
