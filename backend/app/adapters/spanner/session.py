"""Spanner's REST API v1, read with httpx (D527).

No client library: google-cloud-spanner is synchronous gRPC with a session
pool and protobuf of its own, and the REST API gives sessions, `executeSql`,
transactions, mutations and the admin API as JSON. The token is the account's
`GoogleAccessToken`, asked for when the session opens and again with five
minutes left, as BigQuery's is (D480).

A Spanner session is a server object: one per database, made when the
database is first read, made again when Spanner says it is gone (it drops one
idle for an hour), deleted on close.
"""

import asyncio
import hashlib
import time
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.adapters.cloud import CloudAccess, issue
from app.adapters.cloud.requests import GoogleAccessToken
from app.adapters.protocol import AdapterError, ConnectionCheckResult
from app.adapters.resources import Pooling
from app.adapters.spanner.options import SpannerAccount, SpannerConnection
from app.core.translation import say

GOOGLE = "https://spanner.googleapis.com/v1"
TIMEOUT_SECONDS = 60.0
RENEW_SECONDS = 300.0
SHOWN_MESSAGE = 500
# How long a DDL operation or a database being made is waited for.
OPERATION_SECONDS = 300.0
# Instances and databases listed at most (D199's bounds).
LISTED_AT_MOST = 10_000

# gRPC's numbers, which the emulator answers with instead of HTTP's words.
_GRPC = {
    1: "CANCELLED",
    2: "UNKNOWN",
    3: "INVALID_ARGUMENT",
    4: "DEADLINE_EXCEEDED",
    5: "NOT_FOUND",
    6: "ALREADY_EXISTS",
    7: "PERMISSION_DENIED",
    8: "RESOURCE_EXHAUSTED",
    9: "FAILED_PRECONDITION",
    10: "ABORTED",
    11: "OUT_OF_RANGE",
    12: "UNIMPLEMENTED",
    13: "INTERNAL",
    14: "UNAVAILABLE",
    16: "UNAUTHENTICATED",
}

# The 404s that say the thing asked about is not there, rather than a row a
# statement needed (a missing parent row is NOT_FOUND too, checked).
_GONE = ("Instance not found", "Database not found", "Session not found", "Operation not found", "Backup not found", "Backup schedule not found")


class Gone(Exception):
    """Spanner answered that an instance, a database or a session is not there."""


class SessionGone(Gone):
    """The session was dropped by Spanner; a new one is made and the call sent again."""


class Aborted(AdapterError):
    """Spanner aborted a read-write transaction; it may be tried again."""

    def __init__(self) -> None:
        super().__init__("locked", say("Spanner aborted the transaction because of a conflict; try again"))


@dataclass(frozen=True)
class Problem:
    status: str
    message: str
    permission: str = ""


def problem_of(body: Any) -> Problem:
    """Spanner's `{"error": {...}}` or the emulator's `{code, message}` (checked)."""
    if isinstance(body, Mapping):
        inner = body.get("error")
        if isinstance(inner, Mapping):
            return Problem(str(inner.get("status") or ""), str(inner.get("message") or ""), _permission(inner))
        number = body.get("code")
        if isinstance(number, int) and "message" in body:
            return Problem(_GRPC.get(number, ""), str(body.get("message") or ""))
    return Problem("", "")


def _permission(error: Mapping[str, Any]) -> str:
    """The IAM permission Google names in an `ErrorInfo` of a 403 (checked)."""
    details = error.get("details")
    for detail in details if isinstance(details, list) else []:
        metadata = detail.get("metadata") if isinstance(detail, Mapping) else None
        if isinstance(metadata, Mapping) and isinstance(metadata.get("permission"), str):
            return str(metadata["permission"])
    return ""


def refusal(code: int, body: Any) -> Exception:
    """Spanner's status said by what it means (D527)."""
    found = problem_of(body)
    status, message = found.status, found.message
    if message.startswith("Session not found"):
        return SessionGone(message)
    if (code == 404 or status == "NOT_FOUND") and message.startswith(_GONE):
        return Gone(message)
    if status == "ABORTED":
        return Aborted()
    if code == 501 or status == "UNIMPLEMENTED":
        # The emulator answers 501 with no message for what it lacks: backups (checked).
        return AdapterError("config", say("This Spanner does not offer that; the emulator keeps no backups"))
    if code == 401 or status == "UNAUTHENTICATED":
        return AdapterError("auth", say("Google refused the account's token; test the account in Preferences"))
    if (code == 403 or status == "PERMISSION_DENIED") and found.permission:
        # An account that may make and copy backups may still lack restoring one (checked).
        return AdapterError(
            "auth", say("Spanner denied this; the account lacks the permission {permission}", permission=found.permission)
        )
    if code == 403 or status == "PERMISSION_DENIED":
        return AdapterError(
            "auth",
            say(
                "Spanner denied this; the account needs a role: Cloud Spanner Database Reader to read, "
                "Database User to change rows, Database Admin to change structure"
            ),
        )
    if status == "RESOURCE_EXHAUSTED" or code == 429:
        return AdapterError("unknown", say("Spanner's quota or rate limit was reached; try again later"))
    if status == "DEADLINE_EXCEEDED":
        return AdapterError("timeout", say("Spanner did not finish the statement in time"))
    if message and (400 <= code < 500 or status):
        # About the statement or the request a person wrote; names no secret.
        return AdapterError("config", _shown(message))
    return AdapterError("unknown", say("Spanner refused the request (HTTP {status})", status=code))


def _shown(message: str) -> str:
    # The real service escapes the caret line's newlines once more (checked).
    return message.replace("\\n", "\n")[:SHOWN_MESSAGE]


# A parameter: its Spanner type as JSON ({"code": "INT64"}) and its value as
# the JSON Spanner reads (a string for most types), None for NULL.
type Parameters = Mapping[str, tuple[dict[str, Any], Any]]


def parameter_body(params: Parameters) -> dict[str, Any]:
    if not params:
        return {}
    return {
        "params": {name: value for name, (_, value) in params.items()},
        "paramTypes": {name: type_ for name, (type_, _) in params.items()},
    }


@dataclass(frozen=True)
class ResultSet:
    """An `executeSql` answer: its fields, its rows as JSON, its counts."""

    fields: list[dict[str, Any]]
    rows: list[list[Any]]
    row_count: int | None = None
    transaction: str | None = None
    plan: dict[str, Any] | None = None
    stats: dict[str, Any] = field(default_factory=dict)

    @property
    def names(self) -> list[str]:
        return [str(one.get("name") or "") for one in self.fields]

    def records(self) -> list[dict[str, Any]]:
        names = self.names
        return [dict(zip(names, row, strict=False)) for row in self.rows]


def result_of(body: Mapping[str, Any]) -> ResultSet:
    metadata = body.get("metadata") or {}
    fields = ((metadata.get("rowType") or {}).get("fields")) or []
    stats = body.get("stats") or {}
    count = stats.get("rowCountExact")
    return ResultSet(
        fields=[one for one in fields if isinstance(one, dict)],
        rows=[row for row in body.get("rows") or [] if isinstance(row, list)],
        row_count=None if count is None else int(count),
        transaction=str((metadata.get("transaction") or {}).get("id") or "") or None,
        plan=stats.get("queryPlan") if isinstance(stats.get("queryPlan"), dict) else None,
        stats=stats if isinstance(stats, dict) else {},
    )


def database_path(project: str, instance: str, database: str) -> str:
    return f"projects/{project}/instances/{instance}/databases/{database}"


@dataclass
class Listing:
    items: list[dict[str, Any]] = field(default_factory=list)
    cut: bool = False


class Kept:
    """What a stored connection keeps between requests (D527): the HTTP client,
    its token's end, and one Spanner session per database.

    Kept in the resource store, as ClickHouse's client is, because an adapter
    is made per request and Spanner's sessions are server objects that every
    request would otherwise leave behind until Spanner dropped them.
    """

    def __init__(self) -> None:
        self.client: httpx.AsyncClient | None = None
        self.expires_at: float | None = None
        self.own_project: str | None = None
        self.sessions: dict[str, str] = {}
        self.lock = asyncio.Lock()
        self.session_lock = asyncio.Lock()

    async def close(self) -> None:
        client, self.client = self.client, None
        if client is None:
            return
        for name in list(self.sessions.values()):
            try:
                await client.delete(f"/{name}")
            except httpx.HTTPError:
                pass
        self.sessions.clear()
        await client.aclose()


def kept_key(connector_id: uuid.UUID, options: SpannerConnection) -> str:
    fingerprint = hashlib.sha256(options.model_dump_json().encode()).hexdigest()[:16]
    return f"spanner:{connector_id}:{fingerprint}"


class SpannerSession:
    def __init__(
        self,
        options: SpannerConnection,
        cloud: CloudAccess | None = None,
        pooling: Pooling | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._options = options
        self._cloud = cloud
        self._pooling = pooling
        self._transport = transport
        # Without a store to keep it in (a draft), the client lives as long as
        # this object, and a Spanner session only as long as one call.
        self._own = Kept()
        self._dialects: dict[tuple[str, str], str] = {}

    async def _kept(self) -> Kept:
        if self._pooling is None:
            return self._own
        return await self._pooling.store.get_or_create(
            kept_key(self._pooling.connector_id, self._options), Kept, self._make_kept
        )

    async def _make_kept(self) -> Kept:
        return Kept()

    @property
    def keeps_sessions(self) -> bool:
        return self._pooling is not None

    @property
    def options(self) -> SpannerConnection:
        return self._options

    @property
    def emulated(self) -> bool:
        return not isinstance(self._options, SpannerAccount)

    @property
    def base(self) -> str:
        if isinstance(self._options, SpannerAccount):
            return GOOGLE
        return self._options.endpoint.rstrip("/") + "/v1"

    async def project(self) -> str:
        if self._options.project:
            return self._options.project
        await self.client()
        kept = await self._kept()
        if not kept.own_project:
            raise AdapterError("config", say("The account names no project; write the project in the connection"))
        return kept.own_project

    async def client(self) -> httpx.AsyncClient:
        kept = await self._kept()
        async with kept.lock:
            stale = kept.expires_at is not None and kept.expires_at - time.time() < RENEW_SECONDS
            if kept.client is not None and not stale:
                return kept.client
            headers = {"User-Agent": "DataPlayer"}
            if isinstance(self._options, SpannerAccount):
                token = await issue(self._cloud, self._options.account, ("gcp",), GoogleAccessToken())
                headers["Authorization"] = f"Bearer {token.value}"
                kept.expires_at = token.expires_at
                kept.own_project = token.project
            if kept.client is not None:
                # Only the token was renewed: requests in flight keep the client.
                kept.client.headers.update(headers)
                return kept.client
            kept.client = httpx.AsyncClient(
                base_url=self.base,
                headers=headers,
                timeout=TIMEOUT_SECONDS,
                transport=self._transport,
                trust_env=False,
            )
            return kept.client

    async def aclose(self) -> None:
        """Closes what this object made for itself; the store closes what it keeps."""
        await self._own.close()

    async def call(
        self,
        method: str,
        path: str,
        *,
        params: Mapping[str, Any] | None = None,
        body: Mapping[str, Any] | None = None,
        wait_seconds: float | None = None,
    ) -> dict[str, Any]:
        client = await self.client()
        try:
            answer = await client.request(
                method, path, params=params, json=body, timeout=wait_seconds if wait_seconds is not None else TIMEOUT_SECONDS
            )
        except httpx.TimeoutException:
            raise AdapterError("timeout", say("Spanner did not answer in time")) from None
        except httpx.HTTPError:
            raise AdapterError("network", say("Spanner could not be reached; check the network")) from None
        try:
            parsed = answer.json() if answer.content else {}
        except ValueError:
            parsed = None
        if answer.status_code >= 300:
            raise refusal(answer.status_code, parsed)
        if not isinstance(parsed, dict):
            raise AdapterError("unknown", say("Spanner did not answer with JSON"))
        return parsed

    async def _listed(self, path: str, key: str) -> Listing:
        listing = Listing()
        token: str | None = None
        while True:
            asked: dict[str, Any] = {"pageSize": 1000}
            if token:
                asked["pageToken"] = token
            answer = await self.call("GET", path, params=asked)
            listing.items.extend(item for item in answer.get(key) or [] if isinstance(item, dict))
            token = str(answer.get("nextPageToken") or "") or None
            if len(listing.items) >= LISTED_AT_MOST:
                listing.cut = len(listing.items) > LISTED_AT_MOST or token is not None
                del listing.items[LISTED_AT_MOST:]
                return listing
            if token is None:
                return listing

    # --- the admin API ---------------------------------------------------------

    async def instances(self) -> list[dict[str, Any]]:
        """The project's instances, or only the one the connection names."""
        project = await self.project()
        if self._options.instance:
            found = await self.instance(self._options.instance)
            return [] if found is None else [found]
        listing = await self._listed(f"/projects/{project}/instances", "instances")
        # The emulator lists the instances of every project whose name begins
        # with this one's too (checked: `lab` brings `lab0f7c…`'s).
        own = f"projects/{project}/instances/"
        return [item for item in listing.items if str(item.get("name") or "").startswith(own)]

    async def instance(self, instance: str) -> dict[str, Any] | None:
        if self._options.instance and instance != self._options.instance:
            return None
        project = await self.project()
        try:
            return await self.call("GET", f"/projects/{project}/instances/{instance}")
        except Gone:
            return None

    async def databases(self, instance: str) -> list[dict[str, Any]]:
        project = await self.project()
        listing = await self._listed(f"/projects/{project}/instances/{instance}/databases", "databases")
        for item in listing.items:
            name = str(item.get("name") or "").rsplit("/", 1)[-1]
            self._dialects[(instance, name)] = str(item.get("databaseDialect") or "GOOGLE_STANDARD_SQL")
        return listing.items

    async def database(self, instance: str, database: str) -> dict[str, Any] | None:
        if await self.instance(instance) is None:
            return None
        project = await self.project()
        try:
            body = await self.call("GET", f"/{database_path(project, instance, database)}")
        except Gone:
            return None
        self._dialects[(instance, database)] = str(body.get("databaseDialect") or "GOOGLE_STANDARD_SQL")
        return body

    async def backups(self, instance: str) -> list[dict[str, Any]]:
        """The instance's backups (D540), cut at the listing's bound."""
        project = await self.project()
        return (await self._listed(f"/projects/{project}/instances/{instance}/backups", "backups")).items

    async def backup(self, instance: str, backup: str) -> dict[str, Any] | None:
        if await self.instance(instance) is None:
            return None
        project = await self.project()
        try:
            return await self.call("GET", f"/projects/{project}/instances/{instance}/backups/{backup}")
        except Gone:
            return None

    async def schedules(self, instance: str, database: str) -> list[dict[str, Any]]:
        """A database's backup schedules (D542), cut at the listing's bound."""
        project = await self.project()
        return (await self._listed(f"/{database_path(project, instance, database)}/backupSchedules", "backupSchedules")).items

    async def schedule(self, instance: str, database: str, schedule: str) -> dict[str, Any] | None:
        project = await self.project()
        try:
            return await self.call("GET", f"/{database_path(project, instance, database)}/backupSchedules/{schedule}")
        except Gone:
            return None

    async def dialect(self, instance: str, database: str) -> str:
        """`GOOGLE_STANDARD_SQL` or `POSTGRESQL`, read once per database."""
        known = self._dialects.get((instance, database))
        if known is None:
            if await self.database(instance, database) is None:
                raise Gone(database)
            known = self._dialects[(instance, database)]
        return known

    async def ddl(self, instance: str, database: str) -> list[str]:
        """The database's DDL as Spanner keeps it, one statement each."""
        project = await self.project()
        answer = await self.call("GET", f"/{database_path(project, instance, database)}/ddl")
        return [str(one) for one in answer.get("statements") or []]

    async def update_ddl(
        self, instance: str, database: str, statements: list[str], *, raises: bool = True
    ) -> dict[str, Any]:
        """`updateDatabaseDdl`, waited for: Spanner applies the statements as one batch.

        With `raises` off, a refused statement is left in the operation's
        `error` for the caller to place among the statements.
        """
        project = await self.project()
        operation = await self.call(
            "PATCH", f"/{database_path(project, instance, database)}/ddl", body={"statements": statements}
        )
        return await self.operation(operation, raises=raises)

    async def operation(
        self, operation: dict[str, Any], seconds: float = OPERATION_SECONDS, *, raises: bool = True
    ) -> dict[str, Any]:
        """A long-running operation, polled until it is done; its error said as Spanner's."""
        deadline = time.monotonic() + seconds
        pause = 0.5
        while not operation.get("done"):
            if time.monotonic() > deadline:
                raise AdapterError("timeout", say("Spanner did not finish the change in time; it may still finish"))
            await asyncio.sleep(pause)
            pause = min(pause * 2, 5.0)
            operation = await self.call("GET", f"/{operation.get('name')}")
        error = operation.get("error")
        if isinstance(error, Mapping) and raises:
            code = error.get("code")
            raise refusal(400, {"code": code if isinstance(code, int) else 3, "message": error.get("message") or ""})
        return operation

    # --- sessions and statements -------------------------------------------------

    async def session_name(self, instance: str, database: str, *, fresh: bool = False) -> str:
        """The database's kept Spanner session, made when there is none."""
        project = await self.project()
        path = database_path(project, instance, database)
        kept = await self._kept()
        async with kept.session_lock:
            if not fresh and path in kept.sessions:
                return kept.sessions[path]
            name = await self._create_session(path, "grid")
            kept.sessions[path] = name
            return name

    async def _create_session(self, path: str, label: str) -> str:
        answer = await self.call("POST", f"/{path}/sessions", body={"session": {"labels": {"dataplayer": label}}})
        return str(answer.get("name") or "")

    async def new_session(self, instance: str, database: str) -> str:
        """A session of its own, deleted by whoever asked for it: a console run
        that may be stopped, a transaction where nothing is kept."""
        project = await self.project()
        return await self._create_session(database_path(project, instance, database), "console")

    async def delete_session(self, name: str) -> None:
        try:
            await self.call("DELETE", f"/{name}")
        except (Gone, AdapterError):
            return

    async def on_session(
        self, instance: str, database: str, verb: str, body: Mapping[str, Any], *, wait_seconds: float | None = None
    ) -> dict[str, Any]:
        """A call on the database's kept session, sent again on a new one if
        Spanner dropped it; on a session of its own where nothing is kept."""
        if not self.keeps_sessions:
            name = await self.new_session(instance, database)
            try:
                return await self.call("POST", f"/{name}:{verb}", body=body, wait_seconds=wait_seconds)
            finally:
                await self.delete_session(name)
        name = await self.session_name(instance, database)
        try:
            return await self.call("POST", f"/{name}:{verb}", body=body, wait_seconds=wait_seconds)
        except SessionGone:
            name = await self.session_name(instance, database, fresh=True)
            return await self.call("POST", f"/{name}:{verb}", body=body, wait_seconds=wait_seconds)

    async def query(
        self, instance: str, database: str, sql: str, params: Parameters | None = None
    ) -> ResultSet:
        """A read in a strong single-use read-only transaction (D529)."""
        body: dict[str, Any] = {
            "sql": sql,
            "transaction": {"singleUse": {"readOnly": {"strong": True}}},
            **parameter_body(params or {}),
        }
        return result_of(await self.on_session(instance, database, "executeSql", body))

    async def read_write[T](
        self, instance: str, database: str, work: Any, *, attempts: int = 3
    ) -> T:
        """`work(transaction)` in a read-write transaction, committed; sent again when Spanner aborts it."""
        for attempt in range(attempts):
            transaction = Transaction(self, instance, database)
            try:
                result: T = await work(transaction)
                await transaction.commit()
                return result
            except Aborted:
                await transaction.rollback()
                if attempt == attempts - 1:
                    raise
                await asyncio.sleep(0.2 * (attempt + 1))
            except BaseException:
                await transaction.rollback()
                raise
        raise Aborted()

    async def check(self) -> ConnectionCheckResult:
        """The instances may be listed (D527)."""
        started = time.monotonic()
        try:
            project = await self.project()
            if self._options.instance:
                if await self.instance(self._options.instance) is None:
                    return ConnectionCheckResult(
                        ok=False,
                        message=say('The project has no Spanner instance "{name}"', name=self._options.instance),
                        error_kind="config",
                    )
            else:
                await self.call("GET", f"/projects/{project}/instances", params={"pageSize": 1})
        except AdapterError as failure:
            return ConnectionCheckResult(ok=False, message=failure.message, error_kind=failure.error_kind)
        except Gone:
            return ConnectionCheckResult(ok=False, message=say("Spanner has no such project"), error_kind="config")
        return ConnectionCheckResult(
            ok=True,
            message=say("Connected to Spanner"),
            latency_ms=round((time.monotonic() - started) * 1000),
        )


class Transaction:
    """One read-write transaction, begun inline with its first statement.

    Spanner refuses DML outside one (checked). A statement's `seqno` orders the
    statements of a transaction and makes a retried one safe.
    """

    def __init__(self, session: SpannerSession, instance: str, database: str, name: str | None = None) -> None:
        self._session = session
        self.instance = instance
        self.database = database
        self._name = name
        self.id: str | None = None
        self._seqno = 0
        self.finished = False
        # Mutations sent with the commit (D530).
        self.mutations: list[dict[str, Any]] = []
        self._own_session = False

    async def _session_name(self) -> str:
        if self._name is None:
            if self._session.keeps_sessions:
                self._name = await self._session.session_name(self.instance, self.database)
            else:
                self._name = await self._session.new_session(self.instance, self.database)
                self._own_session = True
        return self._name

    async def _release(self) -> None:
        if self._own_session and self._name is not None:
            await self._session.delete_session(self._name)
            self._own_session = False

    def _selector(self) -> dict[str, Any]:
        return {"id": self.id} if self.id else {"begin": {"readWrite": {}}}

    async def execute(
        self,
        sql: str,
        params: Parameters | None = None,
        *,
        untyped: Mapping[str, Any] | None = None,
        query_mode: str | None = None,
    ) -> ResultSet:
        """A statement in the transaction; `untyped` values are typed by Spanner
        from where each stands (checked), as the console sends them."""
        self._seqno += 1
        body: dict[str, Any] = {
            "sql": sql,
            "transaction": self._selector(),
            "seqno": str(self._seqno),
            **parameter_body(params or {}),
        }
        if untyped:
            body["params"] = dict(untyped)
        if query_mode:
            body["queryMode"] = query_mode
        name = await self._session_name()
        answer = result_of(await self._session.call("POST", f"/{name}:executeSql", body=body))
        if self.id is None and answer.transaction:
            self.id = answer.transaction
        return answer

    async def begin(self) -> None:
        """Begun on its own, for a transaction whose first act is a mutation."""
        if self.id is not None:
            return
        name = await self._session_name()
        answer = await self._session.call("POST", f"/{name}:beginTransaction", body={"options": {"readWrite": {}}})
        self.id = str(answer.get("id") or "") or None

    async def commit(self, mutations: list[dict[str, Any]] | None = None) -> str | None:
        """Committed; the commit's moment, or None when nothing was begun."""
        if self.finished:
            return None
        mutations = [*self.mutations, *(mutations or [])]
        if self.id is None and not mutations:
            self.finished = True
            await self._release()
            return None
        name = await self._session_name()
        body: dict[str, Any] = {"mutations": mutations}
        if self.id is not None:
            body["transactionId"] = self.id
        else:
            body["singleUseTransaction"] = {"readWrite": {}}
        try:
            answer = await self._session.call("POST", f"/{name}:commit", body=body)
        finally:
            self.finished = True
            await self._release()
        return str(answer.get("commitTimestamp") or "") or None

    async def rollback(self) -> None:
        if self.finished or self.id is None:
            self.finished = True
            await self._release()
            return
        self.finished = True
        try:
            name = await self._session_name()
            await self._session.call("POST", f"/{name}:rollback", body={"transactionId": self.id})
        except (AdapterError, Gone):
            pass
        await self._release()
