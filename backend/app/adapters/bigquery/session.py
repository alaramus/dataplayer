"""BigQuery's REST API v2, read with httpx (D480).

No client library: google-cloud-bigquery is synchronous and pulls in gRPC and
Arrow for nothing the JSON API does not give. The token is the account's
`GoogleAccessToken`, asked for when the session opens and again when it has
five minutes left, as GKE's is (D477). One client per session, not a pool.

Google's refusals are said by what they mean (D480): its message is shown
only for a 400, which is about the SQL or the request a person wrote and
names no secret, cut to 500 characters.
"""

import asyncio
import time
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote

import httpx

from app.adapters.bigquery.options import (
    DEFAULT_LOCATION,
    PROJECT,
    BigqueryAccount,
    BigqueryConnection,
    checked_projects,
)
from app.adapters.cloud import CloudAccess, issue
from app.adapters.cloud.requests import GoogleAccessToken
from app.adapters.protocol import AdapterError, ConnectionCheckResult
from app.core.translation import say

GOOGLE = "https://bigquery.googleapis.com/bigquery/v2"
TIMEOUT_SECONDS = 60.0
# How long one call to the query API waits for the job before polling.
WAIT_MS = 20_000
# A token this close to its end is asked for again before a request.
RENEW_SECONDS = 300.0
# Datasets and tables listed per level at most, with a notice past it (D481).
LISTED_AT_MOST = 10_000
SHOWN_MESSAGE = 500
# Every job this source runs says where it came from.
LABEL = {"dataplayer": "grid"}


class Gone(Exception):
    """Google answered 404: a project, dataset or table that is not there."""


@dataclass(frozen=True)
class QueryAnswer:
    """A finished query: its columns, rows as Google gives them, what it cost."""

    schema: list[dict[str, Any]]
    rows: list[dict[str, Any]]
    job_id: str
    bytes_billed: int
    cache_hit: bool
    statement_type: str


@dataclass(frozen=True)
class Estimate:
    """A dry run's answer (D484)."""

    bytes_processed: int
    statement_type: str
    location: str | None


@dataclass
class Listing:
    items: list[dict[str, Any]] = field(default_factory=list)
    # Whether the level held more than was listed.
    cut: bool = False


def _reason(body: Any) -> tuple[str, str]:
    error = body.get("error") if isinstance(body, Mapping) else None
    if not isinstance(error, Mapping):
        return "", ""
    message = str(error.get("message") or "")
    errors = error.get("errors")
    reason = ""
    if isinstance(errors, list) and errors and isinstance(errors[0], Mapping):
        reason = str(errors[0].get("reason") or "")
    return reason, message


def refusal(status: int, body: Any) -> Exception:
    """Google's status said by what it means (D480)."""
    reason, message = _reason(body)
    if status == 404:
        return Gone(message)
    if reason == "bytesBilledLimitExceeded":
        return AdapterError(
            "config", say("The query would bill more than this connection's cost ceiling; Google refused it")
        )
    if status == 401:
        return AdapterError("auth", say("Google refused the account's token; test the account in Preferences"))
    if status == 403:
        if reason == "billingNotEnabled":
            return AdapterError("config", say("Billing is not enabled for the billing project"))
        if reason in ("quotaExceeded", "rateLimitExceeded"):
            return AdapterError("unknown", say("BigQuery's quota or rate limit was reached; try again later"))
        return AdapterError(
            "auth",
            say(
                "BigQuery denied this; the account needs a role: "
                "BigQuery Data Viewer to read, Job User to query, Data Editor to change"
            ),
        )
    if status == 400 and message:
        return AdapterError("config", message[:SHOWN_MESSAGE])
    return AdapterError("unknown", say("BigQuery refused the request (HTTP {status})", status=status))


# A named parameter: its BigQuery type and its value as text, None for NULL.
type Parameters = Mapping[str, tuple[str, str | None]]


def parameter_list(params: Parameters) -> list[dict[str, Any]]:
    """Named query parameters; a NULL is a value left out (checked)."""
    return [
        {
            "name": name,
            "parameterType": {"type": type_},
            "parameterValue": {} if value is None else {"value": value},
        }
        for name, (type_, value) in params.items()
    ]


@dataclass(frozen=True)
class Job:
    """A job this source started, by its own id (D485)."""

    id: str
    location: str


def job_error(body: Mapping[str, Any]) -> tuple[str, str] | None:
    """A finished job's failure: Google's reason and message, or nothing."""
    error = (body.get("status") or {}).get("errorResult")
    if not isinstance(error, Mapping):
        return None
    return str(error.get("reason") or ""), str(error.get("message") or "")


class BigquerySession:
    def __init__(
        self,
        options: BigqueryConnection,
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

    @property
    def options(self) -> BigqueryConnection:
        return self._options

    @property
    def base(self) -> str:
        if isinstance(self._options, BigqueryAccount):
            return GOOGLE
        return self._options.endpoint.rstrip("/") + "/bigquery/v2"

    def connection_string(self) -> str:
        """`bigquery://<billing project>`; never a token (D15)."""
        # A connection naming no project bills the key's, known once signed in.
        return f"bigquery://{self._options.project or self._own_project or ''}"

    @property
    def location(self) -> str:
        if isinstance(self._options, BigqueryAccount) and self._options.location:
            return self._options.location
        return DEFAULT_LOCATION

    @property
    def ceiling(self) -> int | None:
        return self._options.ceiling_bytes if isinstance(self._options, BigqueryAccount) else None

    async def billing_project(self) -> str:
        """The project every job runs and is billed in."""
        if self._options.project:
            return self._options.project
        await self.client()
        if not self._own_project:
            raise AdapterError(
                "config", say("The account names no project; write the billing project in the connection")
            )
        return self._own_project

    async def projects(self) -> list[str]:
        """The billing project first, then the more projects to show."""
        shown = [await self.billing_project()]
        if isinstance(self._options, BigqueryAccount):
            shown += checked_projects(self._options.more_projects, PROJECT)
        return list(dict.fromkeys(shown))

    async def client(self) -> httpx.AsyncClient:
        async with self._lock:
            stale = self._expires_at is not None and self._expires_at - time.time() < RENEW_SECONDS
            if self._client is not None and not stale:
                return self._client
            headers = {"User-Agent": "DataPlayer"}
            if isinstance(self._options, BigqueryAccount):
                token = await issue(self._cloud, self._options.account, ("gcp",), GoogleAccessToken())
                headers["Authorization"] = f"Bearer {token.value}"
                self._expires_at = token.expires_at
                self._own_project = token.project
            if self._client is not None:
                # Only the token was renewed: requests in flight keep the client.
                self._client.headers.update(headers)
                return self._client
            self._client = httpx.AsyncClient(
                base_url=self.base, headers=headers, timeout=TIMEOUT_SECONDS, transport=self._transport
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
        client = await self.client()
        try:
            answer = await client.request(method, path, params=params, json=body)
        except httpx.TimeoutException:
            raise AdapterError("timeout", say("BigQuery did not answer in time")) from None
        except httpx.HTTPError:
            raise AdapterError("network", say("BigQuery could not be reached; check the network")) from None
        try:
            parsed = answer.json() if answer.content else {}
        except ValueError:
            parsed = None
        if answer.status_code >= 300:
            raise refusal(answer.status_code, parsed)
        if not isinstance(parsed, dict):
            raise AdapterError("unknown", say("BigQuery did not answer with JSON"))
        return parsed

    async def _listed(self, path: str, key: str, params: Mapping[str, Any] | None = None) -> Listing:
        listing = Listing()
        token: str | None = None
        while True:
            asked = {**(params or {}), "maxResults": 1000}
            if token:
                asked["pageToken"] = token
            answer = await self.call("GET", path, params=asked)
            items = answer.get(key)
            listing.items.extend(item for item in items or [] if isinstance(item, dict))
            token = str(answer.get("nextPageToken") or "") or None
            if len(listing.items) >= LISTED_AT_MOST:
                listing.cut = len(listing.items) > LISTED_AT_MOST or token is not None
                del listing.items[LISTED_AT_MOST:]
                return listing
            if token is None:
                return listing

    async def datasets(self, project: str) -> Listing:
        # Hidden datasets — a query's anonymous results among them — stay hidden.
        return await self._listed(f"/projects/{project}/datasets", "datasets")

    async def dataset(self, project: str, dataset: str) -> dict[str, Any] | None:
        try:
            return await self.call("GET", f"/projects/{project}/datasets/{dataset}")
        except Gone:
            return None

    async def tables(self, project: str, dataset: str) -> Listing:
        return await self._listed(f"/projects/{project}/datasets/{dataset}/tables", "tables")

    async def table(self, project: str, dataset: str, table: str) -> dict[str, Any] | None:
        """`tables.get`: the schema, counts, partitioning and the rest (D481)."""
        try:
            return await self.call("GET", f"/projects/{project}/datasets/{dataset}/tables/{_path(table)}")
        except Gone:
            return None

    async def table_rows(
        self, project: str, dataset: str, table: str, *, start: int, count: int, fields: list[str]
    ) -> tuple[list[dict[str, Any]], int | None]:
        """`tabledata.list`: rows without a query, which costs nothing (D482)."""
        params: dict[str, Any] = {
            "startIndex": str(start),
            "maxResults": count,
            "formatOptions.useInt64Timestamp": "true",
        }
        if fields:
            params["selectedFields"] = ",".join(fields)
        answer = await self.call(
            "GET", f"/projects/{project}/datasets/{dataset}/tables/{_path(table)}/data", params=params
        )
        rows = [row for row in answer.get("rows") or [] if isinstance(row, dict)]
        total = answer.get("totalRows")
        # The emulator ignores startIndex and maxResults (D489); a page is
        # never more than it asked for.
        return rows[:count], int(total) if total is not None else None

    def _job(self, sql: str, params: Parameters, location: str | None) -> dict[str, Any]:
        body: dict[str, Any] = {
            "query": sql,
            "useLegacySql": False,
            "location": location or self.location,
            "formatOptions": {"useInt64Timestamp": True},
            "labels": LABEL,
            "requestId": str(uuid.uuid4()),
        }
        if params:
            body["parameterMode"] = "NAMED"
            body["queryParameters"] = parameter_list(params)
        return body

    async def estimate(self, sql: str, params: Parameters, location: str | None = None) -> Estimate:
        """A dry run, which is free (D484)."""
        project = await self.billing_project()
        answer = await self.call(
            "POST", f"/projects/{project}/queries", body={**self._job(sql, params, location), "dryRun": True}
        )
        return Estimate(
            bytes_processed=int(answer.get("totalBytesProcessed") or 0),
            statement_type=str(answer.get("statementType") or ""),
            location=str(answer.get("location") or "") or None,
        )

    async def query(
        self,
        sql: str,
        params: Parameters,
        *,
        rows: int,
        location: str | None = None,
    ) -> QueryAnswer:
        """Run a query and read up to `rows` of its result.

        Carries the ceiling as `maximumBytesBilled`, so Google refuses what an
        estimate missed (D484).
        """
        project = await self.billing_project()
        body = {**self._job(sql, params, location), "timeoutMs": WAIT_MS, "maxResults": rows}
        if self.ceiling is not None:
            body["maximumBytesBilled"] = str(self.ceiling)
        answer = await self.call("POST", f"/projects/{project}/queries", body=body)
        reference = answer.get("jobReference") or {}
        job_id = str(reference.get("jobId") or "")
        where = str(reference.get("location") or answer.get("location") or location or self.location)
        found: list[dict[str, Any]] = []
        while True:
            if answer.get("jobComplete") is False:
                answer = await self._results(project, job_id, where, rows, None)
                continue
            found.extend(row for row in answer.get("rows") or [] if isinstance(row, dict))
            token = str(answer.get("pageToken") or "") or None
            if len(found) >= rows or token is None:
                break
            answer = await self._results(project, job_id, where, rows - len(found), token)
        schema = (answer.get("schema") or {}).get("fields") or []
        return QueryAnswer(
            schema=[one for one in schema if isinstance(one, dict)],
            rows=found[:rows],
            job_id=job_id,
            bytes_billed=int(answer.get("totalBytesBilled") or 0),
            cache_hit=answer.get("cacheHit") is True,
            statement_type=str(answer.get("statementType") or ""),
        )

    async def _results(
        self, project: str, job_id: str, location: str, rows: int, token: str | None
    ) -> dict[str, Any]:
        params: dict[str, Any] = {
            "location": location,
            "timeoutMs": WAIT_MS,
            "maxResults": rows,
            "formatOptions.useInt64Timestamp": "true",
        }
        if token:
            params["pageToken"] = token
        return await self.call("GET", f"/projects/{project}/queries/{job_id}", params=params)

    # --- jobs the console runs (D485) ----------------------------------------

    async def insert_job(
        self, sql: str, params: Parameters, *, location: str | None, job_label: str, dry: bool = False
    ) -> tuple[Job, dict[str, Any]]:
        """`jobs.insert` with an id made here, so Stop can name it at once.

        A real run carries the ceiling as `maximumBytesBilled` (D484).
        """
        project = await self.billing_project()
        job = Job(id=f"dataplayer_{uuid.uuid4().hex}", location=location or self.location)
        query: dict[str, Any] = {"query": sql, "useLegacySql": False}
        if params:
            query["parameterMode"] = "NAMED"
            query["queryParameters"] = parameter_list(params)
        if self.ceiling is not None and not dry:
            query["maximumBytesBilled"] = str(self.ceiling)
        answer = await self.call(
            "POST",
            f"/projects/{project}/jobs",
            body={
                "jobReference": {"projectId": project, "jobId": job.id, "location": job.location},
                "configuration": {"dryRun": dry, "labels": {"dataplayer": job_label}, "query": query},
            },
        )
        where = str((answer.get("jobReference") or {}).get("location") or job.location)
        return Job(id=job.id, location=where), answer

    async def job(self, job: Job) -> dict[str, Any]:
        project = await self.billing_project()
        return await self.call("GET", f"/projects/{project}/jobs/{job.id}", params={"location": job.location})

    async def finished(self, job: Job, *, deadline: float) -> dict[str, Any] | None:
        """The job once it is done, waiting on Google's side; None past the deadline."""
        project = await self.billing_project()
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                return None
            try:
                await self.call(
                    "GET",
                    f"/projects/{project}/queries/{job.id}",
                    params={"location": job.location, "timeoutMs": int(min(left, WAIT_MS / 1000) * 1000), "maxResults": 0},
                )
            except AdapterError as failure:
                # A failed job answers the wait with its own error, a cancelled
                # one with 499; the job itself says what happened, below.
                if failure.error_kind in ("network", "timeout"):
                    raise
            body = await self.job(job)
            if (body.get("status") or {}).get("state") == "DONE":
                return body

    async def job_rows(
        self, job_id: str, location: str, *, rows: int
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]], bool]:
        """A finished job's schema and up to `rows` rows, and whether more were left."""
        project = await self.billing_project()
        found: list[dict[str, Any]] = []
        token: str | None = None
        schema: list[dict[str, Any]] = []
        while True:
            answer = await self._results(project, job_id, location, rows + 1 - len(found), token)
            schema = [one for one in (answer.get("schema") or {}).get("fields") or [] if isinstance(one, dict)]
            found.extend(row for row in answer.get("rows") or [] if isinstance(row, dict))
            token = str(answer.get("pageToken") or "") or None
            if len(found) > rows or token is None:
                return schema, found[:rows], len(found) > rows

    async def cancel_job(self, job: Job) -> None:
        project = await self.billing_project()
        try:
            await self.call("POST", f"/projects/{project}/jobs/{job.id}/cancel", params={"location": job.location})
        except Gone:
            return

    async def children(self, parent: Job) -> list[dict[str, Any]]:
        """A script's statements as the jobs it made, in the order they ran."""
        project = await self.billing_project()
        answer = await self.call(
            "GET", f"/projects/{project}/jobs", params={"parentJobId": parent.id, "projection": "full", "maxResults": 1000}
        )
        jobs = [one for one in answer.get("jobs") or [] if isinstance(one, dict)]
        return sorted(jobs, key=lambda one: int((one.get("statistics") or {}).get("creationTime") or 0))

    async def check(self) -> ConnectionCheckResult:
        """`projects.list` and a dry run of `SELECT 1`: the account may list
        and run jobs in the billing project (D480)."""
        started = time.monotonic()
        try:
            await self.call("GET", "/projects", params={"maxResults": 1})
            await self.estimate("SELECT 1", {})
        except AdapterError as failure:
            return ConnectionCheckResult(ok=False, message=failure.message, error_kind=failure.error_kind)
        except Gone:
            return ConnectionCheckResult(
                ok=False, message=say("BigQuery has no such billing project"), error_kind="config"
            )
        return ConnectionCheckResult(
            ok=True,
            message=say("Connected to BigQuery"),
            latency_ms=round((time.monotonic() - started) * 1000),
        )


def _path(table: str) -> str:
    """A table's name in a path: it may hold a space or other characters."""
    return quote(table, safe="")
