"""One DynamoDB endpoint asked through the shared AWS API (D511).

An account's region, or DynamoDB Local's address with a key of the
connection's that never expires. Every call goes through `AwsApi`, which owns
boto3 and reduces a refusal to a kind and a sentence (D505).
"""

from collections.abc import Collection, Mapping
from typing import Any
from urllib.parse import urlsplit

from app.adapters.aws_api import AwsApi, Words
from app.adapters.cloud import CloudAccess, IssuedSecret
from app.adapters.dynamodb.options import (
    LOCAL_REGION,
    DynamodbAccount,
    DynamodbLocal,
    DynamodbOptions,
)
from app.core.translation import N_

WORDS = Words(
    denied=N_("AWS denied this; the account needs AmazonDynamoDBReadOnlyAccess, and AmazonDynamoDBFullAccess to change tables"),
    missing=N_("There is no such table in this region"),
    bad_request=N_("DynamoDB refused this request"),
    refused=N_("DynamoDB refused the request"),
)

# What DynamoDB Local is given for a secret: it checks none.
_LOCAL_SECRET = "local"


class DynamodbSession:
    def __init__(self, options: DynamodbOptions, cloud: CloudAccess | None, api: AwsApi | None = None) -> None:
        self.options = options
        self.local = isinstance(options, DynamodbLocal)
        if api is not None:
            self._api = api
        elif isinstance(options, DynamodbAccount):
            self._api = AwsApi(options.account, options.region, WORDS, cloud)
        else:
            keys = IssuedSecret(value=_LOCAL_SECRET, user=options.access_key_id, expires_at=None)
            region = options.region or LOCAL_REGION
            self._api = AwsApi("", region, WORDS, None, endpoint=options.endpoint, keys=keys)

    @property
    def api(self) -> AwsApi:
        return self._api

    async def call(
        self, operation: str, params: Mapping[str, Any] | None = None, *, passing: Collection[str] = ()
    ) -> dict[str, Any]:
        return await self._api.call("dynamodb", operation, params, passing=passing)

    async def region(self) -> str:
        return await self._api.region()

    def connection_string(self) -> str:
        return endpoint_of(self.options)


def endpoint_of(options: DynamodbOptions) -> str:
    """Where requests go; for an account, the region is said by the check."""
    if isinstance(options, DynamodbLocal):
        return options.endpoint
    region = options.region
    return f"https://dynamodb.{region}.amazonaws.com" if region else "https://dynamodb.amazonaws.com"


def draft_endpoint(options: Mapping[str, Any]) -> str | None:
    if options.get("auth_method") == "local":
        endpoint = options.get("endpoint")
        if not isinstance(endpoint, str) or not endpoint:
            return None
        try:
            parts = urlsplit(endpoint)
        except ValueError:
            return None
        return endpoint if parts.scheme in ("http", "https") and parts.hostname else None
    region = options.get("region")
    if isinstance(region, str) and region:
        return f"https://dynamodb.{region}.amazonaws.com"
    return "https://dynamodb.amazonaws.com"
