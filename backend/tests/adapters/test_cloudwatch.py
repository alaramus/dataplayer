"""CloudWatch Logs, CloudTrail and CloudWatch Metrics through an AWS account
(D505–D508).

Logs and metrics answer through moto in this process; CloudTrail's
LookupEvents has no moto, so its pages answer from a fake of the call.
"""

import time
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import boto3
import pytest
from moto import mock_aws

from app.adapters.aws_api import AwsApi, Words
from app.adapters.cloud import AccountKind, IssuedSecret, SecretRequest
from app.adapters.cloud.requests import CloudCredentials
from app.adapters.cloudwatch_logs import events, trail
from app.adapters.cloudwatch_logs.adapter import WORDS, CloudwatchLogsAdapter
from app.adapters.cloudwatch_logs.options import CloudwatchLogsOptions
from app.adapters.cloudwatch_metrics.adapter import (
    CloudwatchMetricsAdapter,
    CloudwatchMetricsOptions,
)
from app.adapters.cloudwatch_metrics.readings import read_all
from app.adapters.fetch import FetchRequest, InFilter, ScalarFilter, Sort
from app.adapters.page_tokens import Tokens
from app.adapters.protocol import AdapterError
from app.adapters.registry import AdapterContext

ACCOUNT = str(uuid.uuid4())
KEY = "AKIAIOSFODNN7EXAMPLE"
SECRET = "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY"
REGION = "eu-west-1"


class FakeCloud:
    """Issues the same keys for the account's region, and counts the asks."""

    def __init__(self) -> None:
        self.asked: list[SecretRequest] = []

    async def issue(
        self, account_id: uuid.UUID, kinds: tuple[AccountKind, ...], request: SecretRequest
    ) -> IssuedSecret:
        assert str(account_id) == ACCOUNT and kinds == ("aws",)
        assert isinstance(request, CloudCredentials)
        self.asked.append(request)
        return IssuedSecret(value=SECRET, user=KEY, expires_at=time.time() + 3600, region=REGION)


@pytest.fixture
def aws(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    for name in ("AWS_PROFILE", "AWS_ENDPOINT_URL"):
        monkeypatch.delenv(name, raising=False)
    with mock_aws():
        yield


def _client(service: str) -> Any:
    return boto3.client(service, region_name=REGION, aws_access_key_id=KEY, aws_secret_access_key=SECRET)


def _api(region: str = "") -> AwsApi:
    return AwsApi(ACCOUNT, region, WORDS, FakeCloud())


def _request(node_id: str, **changes: Any) -> FetchRequest:
    return FetchRequest.model_validate({"node_id": node_id, "limit": 100, "offset": 0} | changes)


def _logs() -> CloudwatchLogsAdapter:
    options = CloudwatchLogsOptions.model_validate({"account": ACCOUNT})
    return CloudwatchLogsAdapter(options, AdapterContext(home_dir=Path(".")), api=_api())


def _seed_logs(count: int = 6) -> int:
    logs = _client("logs")
    logs.create_log_group(logGroupName="/app/web")
    logs.create_log_group(logGroupName="/app/worker")
    for stream in ("a", "b"):
        logs.create_log_stream(logGroupName="/app/web", logStreamName=stream)
    now = int(time.time() * 1000)
    for stream in ("a", "b"):
        logs.put_log_events(
            logGroupName="/app/web",
            logStreamName=stream,
            logEvents=[
                {"timestamp": now - 1000 * (count - i), "message": f"{stream} {i} {'ERROR' if i % 2 else 'ok'}"}
                for i in range(count)
            ],
        )
    return now


@pytest.mark.usefixtures("aws")
async def test_the_region_is_the_account_s_when_the_connection_names_none() -> None:
    api = _api()

    assert await api.region() == REGION
    assert await _api("us-east-2").region() == "us-east-2"


@pytest.mark.usefixtures("aws")
async def test_the_catalog_is_the_trail_and_each_log_group() -> None:
    _seed_logs()
    adapter = _logs()

    top = [node.id for node in await adapter.list_children(None)]
    groups = [node.name for node in await adapter.list_children("groups")]

    assert top == ["trail", "groups"]
    assert groups == ["/app/web", "/app/worker"]
    assert (await adapter.check_connection()).ok


@pytest.mark.usefixtures("aws")
async def test_a_group_s_events_are_rows_filtered_by_stream_and_words() -> None:
    _seed_logs()
    adapter = _logs()

    everything = await adapter.fetch(_request("group:%2Fapp%2Fweb"))
    errors_of_a = await adapter.fetch(
        _request(
            "group:%2Fapp%2Fweb",
            filters=[
                {"column": "log_stream", "op": "eq", "value": "a"},
                {"column": "message", "op": "contains", "value": "ERROR"},
            ],
        )
    )

    assert len(everything.rows) == 12
    assert [row[2] for row in errors_of_a.rows] == ["a 1 ERROR", "a 3 ERROR", "a 5 ERROR"]
    assert {row[1] for row in errors_of_a.rows} == {"a"}
    assert errors_of_a.rows[0][0].endswith("Z")


@pytest.mark.usefixtures("aws")
async def test_pages_are_walked_by_tokens() -> None:
    _seed_logs(count=10)
    adapter = _logs()

    first = await adapter.fetch(_request("group:%2Fapp%2Fweb", limit=8))
    second = await adapter.fetch(_request("group:%2Fapp%2Fweb", limit=8, offset=8))
    third = await adapter.fetch(_request("group:%2Fapp%2Fweb", limit=8, offset=16))

    assert first.has_more and second.has_more and not third.has_more
    assert len(first.rows) + len(second.rows) + len(third.rows) == 20
    seen = [row[4] for row in first.rows + second.rows + third.rows]
    assert len(set(seen)) == 20


def test_a_filter_is_said_in_filterlogevents_own_terms() -> None:
    now = 1_800_000_000.0
    start = datetime(2026, 11, 30, 8, 0, tzinfo=UTC)
    said = events.params_of(
        "/app/web",
        FetchRequest(
            node_id="x",
            filters=[
                ScalarFilter(column="timestamp", op="gte", value=start.isoformat()),
                ScalarFilter(column="timestamp", op="lt", value=(start + timedelta(hours=1)).isoformat()),
                InFilter(column="log_stream", op="in", values=["b", "a"]),
                ScalarFilter(column="message", op="contains", value="timed out"),
            ],
        ),
        now,
    )

    assert said == {
        "logGroupName": "/app/web",
        "startTime": int(start.timestamp() * 1000),
        "endTime": int((start + timedelta(hours=1)).timestamp() * 1000) - 1,
        "logStreamNames": ["a", "b"],
        "filterPattern": '"timed out"',
    }
    # No time named: the last hour, on a whole minute.
    default = events.params_of("/app/web", FetchRequest(node_id="x"), now)
    assert default["startTime"] % 60_000 == 0
    assert now * 1000 - default["startTime"] < 3_660_000
    for wrong in (
        ScalarFilter(column="message", op="contains", value='a "quoted" word'),
        ScalarFilter(column="message", op="eq", value="x"),
        ScalarFilter(column="event_id", op="eq", value="x"),
    ):
        with pytest.raises(ValueError):
            events.params_of("/app/web", FetchRequest(node_id="x", filters=[wrong]), now)


@pytest.mark.usefixtures("aws")
async def test_newest_first_is_refused_and_a_missing_group_is_said() -> None:
    adapter = _logs()

    with pytest.raises(ValueError, match="oldest first"):
        await adapter.fetch(_request("group:%2Fapp%2Fweb", sort=[Sort(column="timestamp", descending=True)]))
    with pytest.raises(AdapterError, match="no such log group"):
        await adapter.fetch(_request("group:%2Fnone"))


class FakeTrail:
    """LookupEvents' pages of fifty, newest first, as AWS answers them."""

    def __init__(self, count: int) -> None:
        moment = datetime(2026, 11, 30, 12, tzinfo=UTC)
        self.events = [
            {
                "EventId": f"id-{i}",
                "EventName": "RunInstances" if i % 3 == 0 else "DescribeInstances",
                "EventSource": "ec2.amazonaws.com",
                "EventTime": moment - timedelta(minutes=i),
                "Username": "alice",
                "ReadOnly": "false" if i % 3 == 0 else "true",
                "Resources": [{"ResourceType": "AWS::EC2::Instance", "ResourceName": f"i-{i}"}],
                "CloudTrailEvent": '{"sourceIPAddress": "203.0.113.9", "errorCode": "AccessDenied"}',
            }
            for i in range(count)
        ]
        self.asked: list[dict[str, Any]] = []

    async def call(self, service: str, operation: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        assert (service, operation) == ("cloudtrail", "lookup_events")
        params = dict(params or {})
        self.asked.append(params)
        start = int(params.get("NextToken") or 0)
        size = params["MaxResults"]
        page = self.events[start : start + size]
        after = start + size
        return {"Events": page} | ({"NextToken": str(after)} if after < len(self.events) else {})


async def test_the_trail_is_who_did_what_newest_first() -> None:
    fake = FakeTrail(120)

    first = await trail.read_page(fake, Tokens(), _request("trail"))  # type: ignore[arg-type]  # the fake answers the one call
    deep = await trail.read_page(fake, Tokens(), _request("trail", offset=100))  # type: ignore[arg-type]  # as above

    assert len(first.rows) == 100 and first.has_more
    row = dict(zip([one.name for one in first.columns], first.rows[0], strict=True))
    assert row["event_name"] == "RunInstances"
    assert row["user"] == "alice"
    assert row["resource_name"] == "i-0"
    assert row["source_ip"] == "203.0.113.9"
    assert row["error_code"] == "AccessDenied"
    assert row["timestamp"] == "2026-11-30T12:00:00Z"
    assert [one[11] for one in deep.rows] == [f"id-{i}" for i in range(100, 120)] and not deep.has_more


def test_the_trail_matches_one_column_at_a_time() -> None:
    said = trail.params_of(
        FetchRequest(
            node_id="trail",
            filters=[
                ScalarFilter(column="timestamp", op="gte", value="2026-11-30T00:00:00Z"),
                ScalarFilter(column="user", op="eq", value="alice"),
            ],
        )
    )

    assert said["LookupAttributes"] == [{"AttributeKey": "Username", "AttributeValue": "alice"}]
    assert said["StartTime"] == datetime(2026, 11, 30, tzinfo=UTC)
    with pytest.raises(ValueError, match="one column at a time"):
        trail.params_of(
            FetchRequest(
                node_id="trail",
                filters=[
                    ScalarFilter(column="user", op="eq", value="alice"),
                    ScalarFilter(column="event_name", op="eq", value="RunInstances"),
                ],
            )
        )
    with pytest.raises(ValueError, match="true or false"):
        trail.params_of(FetchRequest(node_id="trail", filters=[ScalarFilter(column="read_only", op="eq", value="yes")]))


@pytest.mark.usefixtures("aws")
async def test_a_refusal_is_said_by_its_code_never_aws_s_text() -> None:
    denied = AwsApi(ACCOUNT, REGION, Words("denied words", "missing words", "bad words", "refused words"), FakeCloud())

    with pytest.raises(AdapterError, match="missing words") as missing:
        await denied.call("logs", "filter_log_events", {"logGroupName": "/none"})

    assert missing.value.error_kind == "config"
    assert "/none" not in missing.value.message


# --- metrics ---------------------------------------------------------------------


def _seed_metrics() -> None:
    watch = _client("cloudwatch")
    watch.put_metric_data(
        Namespace="AWS/EC2",
        MetricData=[
            {"MetricName": "CPUUtilization", "Dimensions": [{"Name": "InstanceId", "Value": "i-1"}], "Value": 42.0},
            {"MetricName": "CPUUtilization", "Dimensions": [{"Name": "InstanceId", "Value": "i-2"}], "Value": 7.0},
            # A series told apart by more than the instance is not one of its own.
            {
                "MetricName": "CPUUtilization",
                "Dimensions": [{"Name": "InstanceId", "Value": "i-1"}, {"Name": "ImageId", "Value": "ami-1"}],
                "Value": 99.0,
            },
            {"MetricName": "NetworkIn", "Dimensions": [{"Name": "InstanceId", "Value": "i-1"}], "Value": 3000.0},
        ],
    )
    watch.put_metric_data(
        Namespace="AWS/S3",
        MetricData=[
            {
                "MetricName": "BucketSizeBytes",
                "Dimensions": [{"Name": "BucketName", "Value": "photos"}, {"Name": "StorageType", "Value": "StandardStorage"}],
                "Value": 1024.0,
            },
            {
                "MetricName": "BucketSizeBytes",
                "Dimensions": [{"Name": "BucketName", "Value": "photos"}, {"Name": "StorageType", "Value": "GlacierStorage"}],
                "Value": 5.0,
            },
        ],
    )


@pytest.mark.usefixtures("aws")
async def test_a_poll_reads_the_newest_point_of_each_series() -> None:
    _seed_metrics()

    samples = {
        (one.metric, one.field, one.label): (one.value, one.unit)
        for one in await read_all(_api(), datetime.now(UTC) + timedelta(minutes=1))
    }

    assert samples[("ec2", "cpu", "i-1")] == (42.0, "%")
    assert samples[("ec2", "cpu", "i-2")] == (7.0, "%")
    # A sum over five minutes, read per second.
    assert samples[("ec2", "network_in", "i-1")] == (10.0, "B/s")
    assert samples[("s3", "bytes", "photos")] == (1024.0, "B")
    assert not any(key[0] == "rds" for key in samples)


@pytest.mark.usefixtures("aws")
async def test_the_metrics_source_reports_and_offers_its_layouts() -> None:
    _seed_metrics()
    options = CloudwatchMetricsOptions.model_validate({"account": ACCOUNT, "region": REGION})
    adapter = CloudwatchMetricsAdapter(options, AdapterContext(home_dir=Path(".")), api=_api(REGION))

    checked = await adapter.check_connection()
    now = await adapter.fetch(_request("now"))

    assert checked.ok and REGION in checked.message
    assert any(row[0] == "ec2" and row[2] == "i-1" for row in now.rows)
    assert {one.key for one in CloudwatchMetricsAdapter.metric_presets()} == {
        "aws-ec2", "aws-rds", "aws-lambda", "aws-eks", "aws-s3", "aws-dynamodb",
    }
