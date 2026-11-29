"""Cloud Logging's API v2 with httpx and an account's token (D497).

Google's text never reaches the caller: a refusal is reduced to a kind and a
sentence by its status, as BigQuery's are.
"""

import asyncio
import logging
import time
from collections.abc import Mapping
from typing import Any

import httpx

from app.adapters.cloud import CloudAccess, issue
from app.adapters.cloud.requests import GoogleAccessToken
from app.adapters.cloud_logging.options import CloudLoggingOptions
from app.adapters.protocol import AdapterError
from app.core.logs import record_failure, with_ref
from app.core.translation import N_, say

logger = logging.getLogger(__name__)

API = "https://logging.googleapis.com/v2"
TIMEOUT_SECONDS = 30.0
RENEW_SECONDS = 60.0
# The logs of a project listed at most: more is a project nobody reads by name.
LOGS_AT_MOST = 2000


class CloudLoggingSession:
    def __init__(
        self,
        options: CloudLoggingOptions,
        cloud: CloudAccess | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._options = options
        self._cloud = cloud
        self._transport = transport
        self._client: httpx.AsyncClient | None = None
        self._expires_at: float | None = None
        self._own_project: str | None = None
        self._lock = asyncio.Lock()

    async def project(self) -> str:
        if self._options.project:
            return self._options.project
        await self._signed()
        if not self._own_project:
            raise AdapterError("config", say("Name the project: this account's key names none"))
        return self._own_project

    async def _signed(self) -> httpx.AsyncClient:
        async with self._lock:
            stale = self._expires_at is not None and self._expires_at - time.time() < RENEW_SECONDS
            if self._client is not None and not stale:
                return self._client
            token = await issue(self._cloud, self._options.account, ("gcp",), GoogleAccessToken())
            headers = {"Authorization": f"Bearer {token.value}", "User-Agent": "DataPlayer"}
            self._expires_at = token.expires_at
            self._own_project = token.project
            if self._client is not None:
                self._client.headers.update(headers)
                return self._client
            self._client = httpx.AsyncClient(
                base_url=API, headers=headers, timeout=TIMEOUT_SECONDS, transport=self._transport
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
            raise AdapterError("timeout", say("Cloud Logging did not answer in time")) from None
        except httpx.HTTPError:
            raise AdapterError("network", say("Cloud Logging could not be reached; check the network")) from None
        if answer.status_code >= 300:
            raise refusal(answer.status_code)
        try:
            parsed = answer.json() if answer.content else {}
        except ValueError:
            parsed = None
        if not isinstance(parsed, dict):
            raise AdapterError("unknown", say("Cloud Logging did not answer with JSON"))
        return parsed

    async def logs(self) -> list[str]:
        """Every log of the project, by its full name."""
        project = await self.project()
        names: list[str] = []
        token = ""
        while len(names) < LOGS_AT_MOST:
            params: dict[str, Any] = {"pageSize": 1000}
            if token:
                params["pageToken"] = token
            answer = await self.call("GET", f"/projects/{project}/logs", params=params)
            names += [str(name) for name in answer.get("logNames") or [] if isinstance(name, str)]
            token = str(answer.get("nextPageToken") or "")
            if not token:
                break
        return names[:LOGS_AT_MOST]

    async def entries(self, filter_: str, descending: bool, size: int, token: str) -> dict[str, Any]:
        body: dict[str, Any] = {
            "resourceNames": [f"projects/{await self.project()}"],
            "filter": filter_,
            "orderBy": "timestamp desc" if descending else "timestamp asc",
            "pageSize": size,
        }
        if token:
            body["pageToken"] = token
        return await self.call("POST", "/entries:list", body=body)


def refusal(status: int) -> AdapterError:
    if status == 401:
        return AdapterError("auth", say("Google refused the account's token; test the account in Preferences"))
    if status == 403:
        return AdapterError(
            "auth",
            say("Google denied this; the account needs Logs Viewer, and Private Logs Viewer for data access"),
        )
    if status == 404:
        return AdapterError("config", say("There is no such project, or it keeps no logs"))
    if status == 429:
        return AdapterError("unknown", say("Google asked to slow down; try again in a moment"))
    if status == 400:
        return AdapterError("config", say("Cloud Logging refused this filter"))
    ref = record_failure(logger, N_("Cloud Logging refused a request"), _Refused(status))
    return AdapterError("unknown", with_ref(say("Cloud Logging refused the request"), ref))


class _Refused(Exception):
    def __init__(self, status: int) -> None:
        super().__init__(f"HTTP {status}")
