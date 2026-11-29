"""Log entries as rows, and the grid's filters as Logging's own filter (D498, D499).

Every filter is one expression of Logging's language built here from a closed
set of columns and operators, the value quoted and escaped; nothing a client
writes reaches the API as a filter (D2). Pages are walked by tokens, the one
way the API pages.
"""

import json
from collections import OrderedDict
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.parse import unquote

from app.adapters.cloud_logging.session import CloudLoggingSession
from app.adapters.fetch import (
    FetchColumn,
    FetchRequest,
    FetchResult,
    Filter,
    InFilter,
    NullFilter,
)
from app.adapters.listed import RANGE_OPS, column
from app.core.translation import say

# Google's severities, in order.
SEVERITIES = (
    "DEFAULT", "DEBUG", "INFO", "NOTICE", "WARNING", "ERROR", "CRITICAL", "ALERT", "EMERGENCY",
)
# How deep a page may reach, walked a page of tokens at a time.
DEPTH_CEILING = 10_000
# What Google returns a page at most.
PAGE_AT_MOST = 1000
# A payload shown in a cell, at most; the rest is cut.
PAYLOAD_CHARS = 20_000
AUDIT_LOGS = ("activity", "data_access", "system_event")


@dataclass(frozen=True)
class Shape:
    """One report's columns, and how a column's filter is said to Logging."""

    columns: list[FetchColumn]
    audit: bool


ENTRY_COLUMNS = [
    column("timestamp", "datetime", RANGE_OPS, sortable=True),
    column("severity", "string", ["eq", "gte", "in"]),
    column("log", "string", ["eq"]),
    column("resource_type", "string", ["eq", "in"]),
    column("resource", "string", ["contains"]),
    column("message", "string", ["contains"]),
    column("payload", "string"),
    column("labels", "string", nullable=True),
    column("trace", "string", ["eq"], nullable=True),
    column("insert_id", "string", ["eq"]),
]

AUDIT_COLUMNS = [
    column("timestamp", "datetime", RANGE_OPS, sortable=True),
    column("severity", "string", ["eq", "gte", "in"]),
    column("audit_log", "string", ["eq"]),
    column("principal", "string", ["eq", "contains"], nullable=True),
    column("service", "string", ["eq"], nullable=True),
    column("method", "string", ["contains"], nullable=True),
    column("resource_name", "string", ["contains"], nullable=True),
    column("caller_ip", "string", ["eq"], nullable=True),
    column("status_code", "number", ["eq"], sql="integer", nullable=True),
    column("payload", "string"),
    column("insert_id", "string", ["eq"]),
]

ENTRIES = Shape(ENTRY_COLUMNS, audit=False)
AUDIT = Shape(AUDIT_COLUMNS, audit=True)


def quoted(value: str) -> str:
    """A value as one string literal of Logging's language."""
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def log_id(full: str) -> str:
    """`projects/p/logs/cloudaudit.googleapis.com%2Factivity` → `cloudaudit.googleapis.com/activity`."""
    return unquote(full.rsplit("/logs/", 1)[-1])


class Filters:
    """The expressions a page is read with: the report's own, then the grid's."""

    def __init__(self, project: str, shape: Shape, base: list[str]) -> None:
        self._project = project
        self._shape = shape
        self._parts = list(base)

    def text(self) -> str:
        return " AND ".join(f"({part})" for part in self._parts)

    def add(self, one: Filter) -> None:
        offered = {col.name: col.filter_operators for col in self._shape.columns}
        if one.column not in offered or one.op not in offered[one.column]:
            raise ValueError(say("{column} cannot be filtered that way", column=one.column))
        if isinstance(one, NullFilter):
            raise ValueError(say("{column} cannot be filtered that way", column=one.column))
        values = one.values if isinstance(one, InFilter) else [one.value]
        said = [self._said(one.column, one.op, value) for value in values]
        self._parts.append(" OR ".join(said))

    def _said(self, name: str, op: str, value: str) -> str:
        value = value.strip()
        if name == "timestamp":
            return f"timestamp {_COMPARE[op]} {quoted(_moment(value))}"
        if name == "severity":
            level = value.upper()
            if level not in SEVERITIES:
                raise ValueError(say("A severity is one of {levels}", levels=", ".join(SEVERITIES)))
            return f"severity {'>=' if op == 'gte' else '='} {level}"
        if name == "log":
            full = f"projects/{self._project}/logs/{value.replace('/', '%2F')}"
            return f"logName = {quoted(full)}"
        if name == "audit_log":
            if value not in AUDIT_LOGS:
                raise ValueError(say("An audit log is one of {logs}", logs=", ".join(AUDIT_LOGS)))
            return f"logName = {quoted(_audit_log(self._project, value))}"
        if name == "status_code":
            if not value.lstrip("-").isdigit():
                raise ValueError(say("{column} takes a whole number", column=name))
            return f"protoPayload.status.code = {int(value)}"
        field = _FIELDS[name]
        if op == "contains":
            return " OR ".join(f"{one}:{quoted(value)}" for one in field)
        return " OR ".join(f"{one} = {quoted(value)}" for one in field)


_COMPARE = {"gt": ">", "gte": ">=", "lt": "<", "lte": "<="}
# The fields of an entry a column stands for; *contains* is Logging's `:`.
_FIELDS: dict[str, tuple[str, ...]] = {
    "resource_type": ("resource.type",),
    "resource": ("resource.labels",),
    "message": ("textPayload", "jsonPayload.message", "protoPayload.methodName"),
    "trace": ("trace",),
    "insert_id": ("insertId",),
    "principal": ("protoPayload.authenticationInfo.principalEmail",),
    "service": ("protoPayload.serviceName",),
    "method": ("protoPayload.methodName",),
    "resource_name": ("protoPayload.resourceName",),
    "caller_ip": ("protoPayload.requestMetadata.callerIp",),
}


def _moment(text: str) -> str:
    try:
        at = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError(say("{column} takes a date and time", column="timestamp")) from None
    if at.tzinfo is None:
        at = at.replace(tzinfo=UTC)
    return at.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _audit_log(project: str, which: str) -> str:
    return f"projects/{project}/logs/cloudaudit.googleapis.com%2F{which}"


def audit_filter(project: str) -> str:
    return " OR ".join(f"logName = {quoted(_audit_log(project, one))}" for one in AUDIT_LOGS)


def log_filter(project: str, full_name: str) -> str:
    del project
    return f"logName = {quoted(full_name)}"


# --- rows -------------------------------------------------------------------------


def _json(value: object) -> str:
    text = json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
    return text if len(text) <= PAYLOAD_CHARS else text[:PAYLOAD_CHARS] + "…"


def _payload(entry: dict[str, Any]) -> object:
    for key in ("textPayload", "jsonPayload", "protoPayload"):
        if key in entry:
            return entry[key]
    return None


def _message(entry: dict[str, Any]) -> str:
    if isinstance(entry.get("textPayload"), str):
        return str(entry["textPayload"])
    payload = entry.get("jsonPayload")
    if isinstance(payload, dict):
        for key in ("message", "msg", "MESSAGE", "log"):
            if isinstance(payload.get(key), str):
                return str(payload[key])
        return _json(payload)
    proto = entry.get("protoPayload")
    if isinstance(proto, dict):
        return " ".join(str(proto.get(key) or "") for key in ("serviceName", "methodName", "resourceName")).strip()
    return ""


def _labels(value: object) -> str | None:
    if not isinstance(value, dict) or not value:
        return None
    return ", ".join(f"{key}={value[key]}" for key in sorted(value))


def entry_row(entry: dict[str, Any]) -> list[str | None]:
    resource = entry.get("resource") or {}
    return [
        str(entry.get("timestamp") or ""),
        str(entry.get("severity") or "DEFAULT"),
        log_id(str(entry.get("logName") or "")),
        str(resource.get("type") or ""),
        _labels(resource.get("labels")) or "",
        _message(entry),
        _json(_payload(entry)),
        _labels(entry.get("labels")),
        entry.get("trace"),
        str(entry.get("insertId") or ""),
    ]


def audit_row(entry: dict[str, Any]) -> list[str | None]:
    proto = entry.get("protoPayload") or {}
    status = proto.get("status") or {}
    code = status.get("code")
    return [
        str(entry.get("timestamp") or ""),
        str(entry.get("severity") or "DEFAULT"),
        log_id(str(entry.get("logName") or "")).rsplit("/", 1)[-1],
        (proto.get("authenticationInfo") or {}).get("principalEmail"),
        proto.get("serviceName"),
        proto.get("methodName"),
        proto.get("resourceName"),
        (proto.get("requestMetadata") or {}).get("callerIp"),
        str(code) if isinstance(code, int) else ("0" if status == {} and proto else None),
        _json(proto),
        str(entry.get("insertId") or ""),
    ]


# --- pages ------------------------------------------------------------------------


class Tokens:
    """The token of the page after each one read, per question: a deeper
    page walks from the nearest one kept (D498)."""

    def __init__(self, kept: int = 256) -> None:
        self._kept: OrderedDict[tuple[str, bool, int, int], str] = OrderedDict()
        self._at_most = kept

    def nearest(self, question: str, descending: bool, size: int, offset: int) -> tuple[int, str]:
        best = (0, "")
        for (asked, order, step, at), token in self._kept.items():
            if (asked, order, step) == (question, descending, size) and best[0] < at <= offset:
                best = (at, token)
        return best

    def keep(self, question: str, descending: bool, size: int, at: int, token: str) -> None:
        key = (question, descending, size, at)
        self._kept[key] = token
        self._kept.move_to_end(key)
        while len(self._kept) > self._at_most:
            self._kept.popitem(last=False)


async def read_page(
    session: CloudLoggingSession,
    tokens: Tokens,
    request: FetchRequest,
    shape: Shape,
    base: list[str],
) -> FetchResult:
    project = await session.project()
    filters = Filters(project, shape, base)
    for one in request.filters:
        filters.add(one)
    for sort in request.sort:
        if sort.column != "timestamp":
            raise ValueError(say("Only time sorts here"))
    descending = not request.sort or request.sort[0].descending
    size = min(request.limit, PAGE_AT_MOST)
    if request.offset + size > DEPTH_CEILING:
        raise ValueError(
            say("Pages reach {count} entries deep; narrow the time instead", count=DEPTH_CEILING)
        )
    question = filters.text()
    at, token = tokens.nearest(question, descending, size, request.offset)
    rows: list[dict[str, Any]] = []
    ended = False
    # Walk to the page asked; a page Google answers may be short, so where a
    # page begins is counted in entries read, not in pages.
    while at < request.offset and not ended:
        found, token = await _page(session, question, descending, size, token)
        if at + len(found) > request.offset:
            rows = found[request.offset - at :]
        at += len(found)
        ended = not token
        if token and at <= request.offset:
            tokens.keep(question, descending, size, at, token)
    # Then fill it.
    first = at == request.offset and not rows and not ended
    while (first or (token and not ended)) and len(rows) < size:
        found, token = await _page(session, question, descending, size - len(rows), token)
        rows += found
        first = False
        ended = not token
    if token:
        tokens.keep(question, descending, size, request.offset + min(len(rows), size), token)
    to_row = audit_row if shape.audit else entry_row
    return FetchResult(
        columns=shape.columns,
        rows=[to_row(entry) for entry in rows[:size]],
        has_more=bool(token) or len(rows) > size,
    )


async def _page(
    session: CloudLoggingSession, question: str, descending: bool, size: int, token: str
) -> tuple[list[dict[str, Any]], str]:
    answer = await session.entries(question, descending, size, token)
    found = [one for one in answer.get("entries") or [] if isinstance(one, dict)]
    return found, str(answer.get("nextPageToken") or "")
