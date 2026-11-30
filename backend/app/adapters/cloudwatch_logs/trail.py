"""CloudTrail's event history as a table of who did what (D507).

LookupEvents reads the region's management events of the last ninety days,
newest first, paged by tokens; it takes one attribute to match at a time, so
a second is refused rather than one of them dropped. Each row's own JSON gives
the caller's address and the error.
"""

import json
from datetime import UTC, datetime
from typing import Any

from app.adapters.aws_api import AwsApi
from app.adapters.fetch import (
    FetchColumn,
    FetchRequest,
    FetchResult,
    InFilter,
    NullFilter,
)
from app.adapters.listed import RANGE_OPS, column
from app.adapters.page_tokens import Tokens, walk
from app.core.translation import say

DEPTH_CEILING = 10_000
# What LookupEvents answers a call at most.
PAGE_AT_MOST = 50
PAYLOAD_CHARS = 20_000

# A column matched by equality, and the attribute LookupEvents matches it by.
ATTRIBUTES = {
    "event_name": "EventName",
    "event_source": "EventSource",
    "user": "Username",
    "resource_type": "ResourceType",
    "resource_name": "ResourceName",
    "read_only": "ReadOnly",
    "access_key": "AccessKeyId",
    "event_id": "EventId",
}

COLUMNS: list[FetchColumn] = [
    column("timestamp", "datetime", RANGE_OPS, sortable=True),
    column("event_name", "string", ["eq"]),
    column("event_source", "string", ["eq"]),
    column("user", "string", ["eq"], nullable=True),
    column("resource_type", "string", ["eq"], nullable=True),
    column("resource_name", "string", ["eq"], nullable=True),
    column("source_ip", "string", nullable=True),
    column("error_code", "string", nullable=True),
    column("read_only", "string", ["eq"], nullable=True),
    column("access_key", "string", ["eq"], nullable=True),
    column("payload", "string"),
    column("event_id", "string", ["eq"]),
]


def _moment(text: str) -> datetime:
    try:
        at = datetime.fromisoformat(text.strip().replace("Z", "+00:00"))
    except ValueError:
        raise ValueError(say("{column} takes a date and time", column="timestamp")) from None
    return at if at.tzinfo is not None else at.replace(tzinfo=UTC)


def params_of(request: FetchRequest) -> dict[str, Any]:
    offered = {one.name: one.filter_operators for one in COLUMNS}
    params: dict[str, Any] = {}
    attribute: dict[str, str] | None = None
    for one in request.filters:
        if one.column not in offered or one.op not in offered[one.column] or isinstance(one, NullFilter):
            raise ValueError(say("{column} cannot be filtered that way", column=one.column))
        value = (one.values[0] if isinstance(one, InFilter) else one.value).strip()
        if one.column == "timestamp":
            params["StartTime" if one.op in ("gt", "gte") else "EndTime"] = _moment(value)
            continue
        if attribute is not None:
            raise ValueError(say("CloudTrail matches one column at a time, beside the time"))
        if one.column == "read_only" and value not in ("true", "false"):
            raise ValueError(say("{column} is true or false", column=one.column))
        attribute = {"AttributeKey": ATTRIBUTES[one.column], "AttributeValue": value}
    if attribute is not None:
        params["LookupAttributes"] = [attribute]
    return params


def _shown(value: Any) -> str:
    if isinstance(value, datetime):
        return value.astimezone(UTC).isoformat().replace("+00:00", "Z")
    return str(value or "")


def event_row(event: dict[str, Any]) -> list[str | None]:
    try:
        detail = json.loads(str(event.get("CloudTrailEvent") or "{}"))
    except ValueError:
        detail = {}
    if not isinstance(detail, dict):
        detail = {}
    resources = [one for one in event.get("Resources") or [] if isinstance(one, dict)]
    first = resources[0] if resources else {}
    payload = json.dumps(detail, ensure_ascii=False, sort_keys=True, default=str)
    read_only = event.get("ReadOnly")
    return [
        _shown(event.get("EventTime")),
        str(event.get("EventName") or ""),
        str(event.get("EventSource") or ""),
        event.get("Username"),
        first.get("ResourceType"),
        first.get("ResourceName"),
        detail.get("sourceIPAddress"),
        detail.get("errorCode"),
        str(read_only).lower() if read_only is not None else None,
        event.get("AccessKeyId"),
        payload if len(payload) <= PAYLOAD_CHARS else payload[:PAYLOAD_CHARS] + "…",
        str(event.get("EventId") or ""),
    ]


async def read_page(api: AwsApi, tokens: Tokens, request: FetchRequest) -> FetchResult:
    for sort in request.sort:
        if sort.column != "timestamp" or not sort.descending:
            raise ValueError(say("CloudTrail gives events newest first"))
    params = params_of(request)
    size = request.limit
    if request.offset + size > DEPTH_CEILING:
        raise ValueError(say("Pages reach {count} events deep; narrow the time instead", count=DEPTH_CEILING))

    async def page(asked: int, token: str) -> tuple[list[dict[str, Any]], str]:
        body = {**params, "MaxResults": min(asked, PAGE_AT_MOST)} | ({"NextToken": token} if token else {})
        answer = await api.call("cloudtrail", "lookup_events", body)
        found = [one for one in answer.get("Events") or [] if isinstance(one, dict)]
        return found, str(answer.get("NextToken") or "")

    question = json.dumps(params, sort_keys=True, default=str)
    rows, has_more = await walk(tokens, question, request.offset, size, page)
    return FetchResult(columns=COLUMNS, rows=[event_row(one) for one in rows], has_more=has_more)
