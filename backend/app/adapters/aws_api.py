"""An AWS API asked with boto3 and an account's keys (D505, D508).

Shared by the sources that read one of Amazon's APIs in a region: the keys
are the account's (`CloudCredentials`, D453), issued and cached by the account
and asked again when they near their end; a client is made once per service
and set of keys. Every call runs in a worker thread, since boto3 blocks. A
refusal is reduced to a kind and a sentence by its code, never AWS's message,
which can quote an ARN or a key id (D184). Each source gives the sentences in
its words.

An emulator (DynamoDB Local, D511) is asked at its own address with keys of
the connection's, and no account at all.

boto3 is imported here, by the S3 adapter and by the AWS provider, and by no
source of its own (`.importlinter`).
"""

import logging
import re
import threading
import time
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from functools import cache
from typing import Any

from anyio import to_thread
lazy import boto3
lazy from botocore.config import Config
lazy from botocore.exceptions import (
    BotoCoreError,
    ClientError,
    ConnectTimeoutError,
    EndpointConnectionError,
    ReadTimeoutError,
)

from app.adapters.cloud import CloudAccess, IssuedSecret
from app.adapters.cloud.signin import aws_credentials
from app.adapters.protocol import AdapterError
from app.core.logs import record_failure, with_ref
from app.core.translation import say

logger = logging.getLogger(__name__)

DEFAULT_REGION = "us-east-1"
# Keys this close to their end are asked for again before a call.
RENEW_SECONDS = 120.0
@cache
def _config() -> Config:
    return Config(
        connect_timeout=10, read_timeout=30, retries={"max_attempts": 3, "mode": "standard"}
    )

_DENIED = {"AccessDenied", "AccessDeniedException", "UnauthorizedOperation", "UnauthorizedException"}
_BAD_KEY = {"InvalidClientTokenId", "UnrecognizedClientException", "SignatureDoesNotMatch", "IncompleteSignature"}
_EXPIRED = {"ExpiredToken", "ExpiredTokenException", "RequestExpired"}
_MISSING = {"ResourceNotFoundException", "NoSuchEntity", "ResourceNotFound"}
_THROTTLED = {"ThrottlingException", "Throttling", "TooManyRequestsException", "LimitExceededException"}
_BAD_REQUEST = {"InvalidParameterException", "InvalidParameterValue", "InvalidParameterCombination",
                "ValidationException", "InvalidLookupAttributesException", "InvalidTimeRangeException",
                "MalformedQueryException", "InvalidNextTokenException", "InvalidParameterValueException"}


@dataclass(frozen=True)
class Words:
    """The sentences a refusal is told in, marked `N_` by the source."""

    denied: str
    missing: str
    bad_request: str
    refused: str


class Refused(Exception):
    """A refusal by a code its caller asked to read itself.

    `item` is what DynamoDB answers with a failed condition, when asked for.
    Never shown: the caller says it in its own words.
    """

    def __init__(self, code: str, item: dict[str, Any] | None) -> None:
        super().__init__(code)
        self.code = code
        self.item = item


class AwsApi:
    """One account in one region, asked of any service."""

    def __init__(
        self,
        account: str,
        region: str,
        words: Words,
        cloud: CloudAccess | None,
        *,
        endpoint: str = "",
        keys: IssuedSecret | None = None,
    ) -> None:
        self._account = account
        # Empty until the keys say the account's own.
        self._region = region
        self._words = words
        self._cloud = cloud
        # An emulator's address and the keys it is given, which never expire.
        self._endpoint = endpoint
        self._fixed = keys
        self._keys: IssuedSecret | None = None
        self._clients: dict[str, Any] = {}
        self._lock = threading.Lock()

    async def region(self) -> str:
        """The connection's region, else the account's."""
        if not self._region:
            keys = await self._signed()
            self._region = keys.region or DEFAULT_REGION
        return self._region

    async def keys(self) -> IssuedSecret:
        """The keys the calls are signed with, for a program that signs its
        own (D521); renewed as the calls' are."""
        return await self._signed()

    async def _signed(self) -> IssuedSecret:
        if self._fixed is not None:
            return self._fixed
        keys = self._keys
        if keys is None or (keys.expires_at is not None and keys.expires_at - time.time() < RENEW_SECONDS):
            keys = await aws_credentials(self._cloud, self._account, self._region)
            if self._keys is None or (keys.user, keys.value) != (self._keys.user, self._keys.value):
                with self._lock:
                    self._clients.clear()
            self._keys = keys
        return keys

    def _client(self, service: str, keys: IssuedSecret) -> Any:
        """Blocking: a client loads its service's model. Made in a thread."""
        with self._lock:
            found = self._clients.get(service)
            if found is None:
                session = boto3.session.Session(
                    aws_access_key_id=keys.user,
                    aws_secret_access_key=keys.value,
                    aws_session_token=keys.session_token,
                    region_name=self._region or keys.region or DEFAULT_REGION,
                )
                # boto3's stubs know each service by a literal name; this one is any.
                make: Any = session.client
                found = make(service, config=_config(), endpoint_url=self._endpoint or None)
                self._clients[service] = found
            return found

    async def call(
        self,
        service: str,
        operation: str,
        params: Mapping[str, Any] | None = None,
        *,
        passing: Collection[str] = (),
    ) -> dict[str, Any]:
        """The answer, or a refusal reduced to a kind and a sentence; a code in
        `passing` is raised as `Refused` for the caller to read."""
        keys = await self._signed()

        def run() -> dict[str, Any]:
            answer = getattr(self._client(service, keys), operation)(**dict(params or {}))
            return dict(answer)

        try:
            return await to_thread.run_sync(run)
        except ClientError as failure:
            code = str(failure.response.get("Error", {}).get("Code", ""))
            if code in passing:
                item = failure.response.get("Item")
                raise Refused(code, dict(item) if isinstance(item, Mapping) else None) from None
            raise self._reduced(failure) from None
        except BotoCoreError as failure:
            raise self._reduced(failure) from None

    async def message_of(
        self, service: str, operation: str, params: Mapping[str, Any]
    ) -> tuple[dict[str, Any] | None, str]:
        """The answer, or the service's own message of a refused request.

        For a console, whose person wrote the statement and needs to know what
        is wrong with it; the message is told without ARNs (D516).
        """
        keys = await self._signed()

        def run() -> dict[str, Any]:
            return dict(getattr(self._client(service, keys), operation)(**dict(params)))

        try:
            return await to_thread.run_sync(run), ""
        except ClientError as failure:
            error = failure.response.get("Error", {})
            code = str(error.get("Code", ""))
            if code in _BAD_REQUEST or code == "ConditionalCheckFailedException":
                return None, _without_arns(str(error.get("Message", "")))
            raise self._reduced(failure) from None
        except BotoCoreError as failure:
            raise self._reduced(failure) from None

    def _reduced(self, failure: ClientError | BotoCoreError) -> AdapterError:
        words = self._words
        if isinstance(failure, ConnectTimeoutError | ReadTimeoutError):
            return AdapterError("timeout", say("AWS did not answer in time"))
        if isinstance(failure, EndpointConnectionError):
            return AdapterError("network", say("AWS could not be reached; check the region and the network"))
        if not isinstance(failure, ClientError):
            return AdapterError("unknown", say("AWS did not answer as expected"))
        code = str(failure.response.get("Error", {}).get("Code", ""))
        if code in _BAD_KEY:
            return AdapterError("auth", say("AWS does not accept this access key; check the key and its secret"))
        if code in _EXPIRED:
            return AdapterError("auth", say("These AWS credentials have expired; give the account fresh ones"))
        if code in _DENIED:
            return AdapterError("auth", say(words.denied))
        if code in _MISSING:
            return AdapterError("config", say(words.missing))
        if code in _THROTTLED:
            return AdapterError("unknown", say("AWS asked to slow down; try again in a moment"))
        if code in _BAD_REQUEST:
            return AdapterError("config", say(words.bad_request))
        ref = record_failure(logger, words.refused, _Refused(code))
        return AdapterError("unknown", with_ref(say(words.refused), ref))


def _without_arns(message: str) -> str:
    return re.sub(r"arn:[\w:/.\-*]+", "arn:…", message)[:1000]


class _Refused(Exception):
    """Logged by code alone: the message may name what the caller may not see."""

    def __init__(self, code: str) -> None:
        super().__init__(f"AWS {code or 'error'}")
