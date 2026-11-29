"""A Google Cloud REST API with httpx and an account's token (D497, D500).

Shared by the sources that read one of Google's JSON APIs as a project: the
token is `GoogleAccessToken`, renewed a minute before it expires, the project
is the form's or the key file's, and a refusal is reduced to a kind and a
sentence by its status, never Google's own text, which names projects and
resources. Each source names the API and gives the sentences in its words.
BigQuery keeps a session of its own: its jobs and costs read more of an answer.
"""

import asyncio
import logging
import time
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import httpx

from app.adapters.cloud import CloudAccess, issue
from app.adapters.cloud.requests import GoogleAccessToken
from app.adapters.protocol import AdapterError
from app.core.logs import record_failure, with_ref
from app.core.translation import say

logger = logging.getLogger(__name__)

TIMEOUT_SECONDS = 30.0
RENEW_SECONDS = 60.0


@dataclass(frozen=True)
class Words:
    """The sentences a refusal is told in, marked `N_` by the source."""

    timeout: str
    network: str
    not_json: str
    denied: str
    missing: str
    bad_request: str
    refused: str


class GoogleRest:
    def __init__(
        self,
        base: str,
        account: str,
        project: str,
        words: Words,
        cloud: CloudAccess | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._base = base
        self._account = account
        self._project = project
        self._words = words
        self._cloud = cloud
        self._transport = transport
        self._client: httpx.AsyncClient | None = None
        self._expires_at: float | None = None
        self._own_project: str | None = None
        self._lock = asyncio.Lock()

    async def project(self) -> str:
        if self._project:
            return self._project
        await self._signed()
        if not self._own_project:
            raise AdapterError("config", say("Name the project: this account's key names none"))
        return self._own_project

    async def _signed(self) -> httpx.AsyncClient:
        async with self._lock:
            stale = self._expires_at is not None and self._expires_at - time.time() < RENEW_SECONDS
            if self._client is not None and not stale:
                return self._client
            token = await issue(self._cloud, self._account, ("gcp",), GoogleAccessToken())
            headers = {"Authorization": f"Bearer {token.value}", "User-Agent": "DataPlayer"}
            self._expires_at = token.expires_at
            self._own_project = token.project
            if self._client is not None:
                # Only the token was renewed: requests in flight keep the client.
                self._client.headers.update(headers)
                return self._client
            self._client = httpx.AsyncClient(
                base_url=self._base, headers=headers, timeout=TIMEOUT_SECONDS, transport=self._transport
            )
            return self._client

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def call(
        self,
        method: str,
        path: str,
        *,
        params: Mapping[str, Any] | None = None,
        body: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        client = await self._signed()
        try:
            answer = await client.request(method, path, params=params, json=body)
        except httpx.TimeoutException:
            raise AdapterError("timeout", say(self._words.timeout)) from None
        except httpx.HTTPError:
            raise AdapterError("network", say(self._words.network)) from None
        if answer.status_code >= 300:
            raise self._refusal(answer.status_code)
        try:
            parsed = answer.json() if answer.content else {}
        except ValueError:
            parsed = None
        if not isinstance(parsed, dict):
            raise AdapterError("unknown", say(self._words.not_json))
        return parsed

    def _refusal(self, status: int) -> AdapterError:
        words = self._words
        if status == 401:
            return AdapterError("auth", say("Google refused the account's token; test the account in Preferences"))
        if status == 403:
            return AdapterError("auth", say(words.denied))
        if status == 404:
            return AdapterError("config", say(words.missing))
        if status == 429:
            return AdapterError("unknown", say("Google asked to slow down; try again in a moment"))
        if status == 400:
            return AdapterError("config", say(words.bad_request))
        ref = record_failure(logger, words.refused, _Refused(status))
        return AdapterError("unknown", with_ref(say(words.refused), ref))


class _Refused(Exception):
    """Logged by status alone: the body may name what the caller may not see."""

    def __init__(self, status: int) -> None:
        super().__init__(f"HTTP {status}")
