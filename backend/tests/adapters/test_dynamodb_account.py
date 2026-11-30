"""DynamoDB through an AWS account and its region (D511), answered by moto in
this process: no real account is at hand, so this is the account's path
through the shared AWS API, not AWS itself."""

import time
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import boto3
import pytest
from moto import mock_aws

from app.adapters.cloud import AccountKind, IssuedSecret, SecretRequest
from app.adapters.cloud.requests import CloudCredentials
from app.adapters.dynamodb.adapter import DynamodbAdapter
from app.adapters.dynamodb.options import DynamodbAccount
from app.adapters.fetch import FetchRequest
from app.adapters.registry import AdapterContext

ACCOUNT = str(uuid.uuid4())
KEY = "AKIAIOSFODNN7EXAMPLE"
SECRET = "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY"
REGION = "eu-central-1"


class FakeCloud:
    def __init__(self) -> None:
        self.asked = 0

    async def issue(
        self, account_id: uuid.UUID, kinds: tuple[AccountKind, ...], request: SecretRequest
    ) -> IssuedSecret:
        assert str(account_id) == ACCOUNT and kinds == ("aws",)
        assert isinstance(request, CloudCredentials)
        self.asked += 1
        return IssuedSecret(value=SECRET, user=KEY, expires_at=time.time() + 3600, region=REGION)


@pytest.fixture
def aws(monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    for name in ("AWS_PROFILE", "AWS_ENDPOINT_URL", "AWS_ENDPOINT_URL_DYNAMODB"):
        monkeypatch.delenv(name, raising=False)
    with mock_aws():
        client = boto3.client("dynamodb", region_name=REGION, aws_access_key_id=KEY, aws_secret_access_key=SECRET)
        client.create_table(
            TableName="events",
            KeySchema=[{"AttributeName": "id", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "id", "AttributeType": "S"}],
            ProvisionedThroughput={"ReadCapacityUnits": 5, "WriteCapacityUnits": 2},
        )
        for index in range(5):
            client.put_item(TableName="events", Item={"id": {"S": f"e{index}"}, "n": {"N": str(index)}})
        yield client


def _adapter(cloud: FakeCloud) -> DynamodbAdapter:
    options = DynamodbAccount.model_validate({"account": ACCOUNT})
    return DynamodbAdapter(options, AdapterContext(home_dir=Path("."), cloud=cloud))


@pytest.mark.usefixtures("aws")
async def test_an_account_reads_the_tables_of_its_own_region() -> None:
    cloud = FakeCloud()
    adapter = _adapter(cloud)
    check = await adapter.check_connection()
    assert check.ok and REGION in check.message
    assert [node.name for node in await adapter.list_children(None)] == ["Region", "events"]
    page = await adapter.fetch(FetchRequest(node_id="events", filters=[{"column": "id", "op": "eq", "value": "e3"}]))
    assert page.rows == [["e3", "3"]]
    assert cloud.asked == 1


@pytest.mark.usefixtures("aws")
async def test_provisioned_capacity_is_reported() -> None:
    adapter = _adapter(FakeCloud())
    page = await adapter.fetch(FetchRequest(node_id="\\region/capacity"))
    assert page.rows == [["events", None, "provisioned", "5", "2"]]


@pytest.mark.usefixtures("aws")
async def test_a_denied_account_is_told_what_policy_it_needs(monkeypatch: pytest.MonkeyPatch) -> None:
    from botocore.exceptions import ClientError

    adapter = _adapter(FakeCloud())

    def denied(*_: Any, **__: Any) -> Any:
        raise ClientError(
            {"Error": {"Code": "AccessDeniedException", "Message": f"arn:aws:iam::123:user/x {KEY} is not authorized"}},
            "ListTables",
        )

    assert (await adapter.check_connection()).ok
    client = adapter._session.api._clients["dynamodb"]  # noqa: SLF001 - the client boto3 made
    monkeypatch.setattr(client, "list_tables", denied)
    check = await adapter.check_connection()
    assert not check.ok and check.error_kind == "auth"
    assert "AmazonDynamoDBReadOnlyAccess" in check.message and KEY not in check.message
