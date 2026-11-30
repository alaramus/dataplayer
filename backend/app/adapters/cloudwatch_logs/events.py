"""A log group's events as rows, the grid's filters as FilterLogEvents' own (D506).

Every filter is built here from a closed set of columns and operators: a time
becomes `startTime` and `endTime`, a stream `logStreamNames`, and words in the
message terms of a filter pattern, each one quoted; nothing a client writes
reaches the API as a pattern (D2). FilterLogEvents answers oldest first and
pages by tokens; it scans the time asked, so a time no filter names is the
last hour.
"""

import time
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

# How deep a page may reach, walked a page of tokens at a time.
DEPTH_CEILING = 10_000
# What FilterLogEvents answers a call at most.
PAGE_AT_MOST = 10_000
# The time read when no filter names one.
DEFAULT_WINDOW_SECONDS = 3600
# Calls one page may spend: a pattern matching little in a long time answers
# many empty pages, each a request.
CALLS_AT_MOST = 30
# logStreamNames takes at most this many.
STREAMS_AT_MOST = 100

COLUMNS: list[FetchColumn] = [
    column("timestamp", "datetime", RANGE_OPS, sortable=True),
    column("log_stream", "string", ["eq", "in"]),
    column("message", "string", ["contains"]),
    column("ingestion_time", "datetime"),
    column("event_id", "string"),
]


def _millis(text: str) -> int:
    try:
        at = datetime.fromisoformat(text.strip().replace("Z", "+00:00"))
    except ValueError:
        raise ValueError(say("{column} takes a date and time", column="timestamp")) from None
    if at.tzinfo is None:
        at = at.replace(tzinfo=UTC)
    return int(at.timestamp() * 1000)


def _shown(millis: Any) -> str:
    if not isinstance(millis, int | float):
        return ""
    return datetime.fromtimestamp(millis / 1000, UTC).isoformat().replace("+00:00", "Z")


def term(value: str) -> str:
    """A word or phrase the message must hold, as one quoted term of a pattern."""
    text = value.strip()
    if not text or '"' in text or "\\" in text:
        raise ValueError(say("Search the message for words without quotes or backslashes"))
    return f'"{text}"'


def params_of(group: str, request: FetchRequest, now: float | None = None) -> dict[str, Any]:
    """FilterLogEvents' parameters for a page's filters, before paging."""
    offered = {one.name: one.filter_operators for one in COLUMNS}
    start: int | None = None
    end: int | None = None
    streams: list[str] = []
    terms: list[str] = []
    for one in request.filters:
        if one.column not in offered or one.op not in offered[one.column] or isinstance(one, NullFilter):
            raise ValueError(say("{column} cannot be filtered that way", column=one.column))
        values = one.values if isinstance(one, InFilter) else [one.value]
        if one.column == "timestamp":
            moment = _millis(values[0]) + (1 if one.op == "gt" else 0)
            if one.op in ("gt", "gte"):
                start = moment if start is None else max(start, moment)
            else:
                moment = _millis(values[0]) - (1 if one.op == "lt" else 0)
                end = moment if end is None else min(end, moment)
        elif one.column == "log_stream":
            streams += [value.strip() for value in values if value.strip()]
        else:
            terms.append(term(values[0]))
    if len(streams) > STREAMS_AT_MOST:
        raise ValueError(say("Name at most {count} log streams", count=STREAMS_AT_MOST))
    if start is None:
        # On a whole minute, so the pages of one look share their tokens.
        moment = int((now or time.time()) - DEFAULT_WINDOW_SECONDS)
        start = (moment - moment % 60) * 1000
    params: dict[str, Any] = {"logGroupName": group, "startTime": start}
    if end is not None:
        params["endTime"] = end
    if streams:
        params["logStreamNames"] = sorted(set(streams))
    if terms:
        # Terms side by side must all be found.
        params["filterPattern"] = " ".join(terms)
    return params


def event_row(event: dict[str, Any]) -> list[str | None]:
    return [
        _shown(event.get("timestamp")),
        str(event.get("logStreamName") or ""),
        str(event.get("message") or "").rstrip("\n"),
        _shown(event.get("ingestionTime")),
        str(event.get("eventId") or ""),
    ]


async def read_page(api: AwsApi, tokens: Tokens, group: str, request: FetchRequest) -> FetchResult:
    for sort in request.sort:
        if sort.column != "timestamp" or sort.descending:
            raise ValueError(say("CloudWatch Logs gives events oldest first; narrow the time to see the newest"))
    params = params_of(group, request)
    size = min(request.limit, PAGE_AT_MOST)
    if request.offset + size > DEPTH_CEILING:
        raise ValueError(say("Pages reach {count} events deep; narrow the time instead", count=DEPTH_CEILING))
    calls = 0

    async def page(asked: int, token: str) -> tuple[list[dict[str, Any]], str]:
        nonlocal calls
        calls += 1
        if calls > CALLS_AT_MOST:
            raise ValueError(say("Too few events match in this much time; narrow the time"))
        body = {**params, "limit": asked} | ({"nextToken": token} if token else {})
        answer = await api.call("logs", "filter_log_events", body)
        found = [one for one in answer.get("events") or [] if isinstance(one, dict)]
        return found, str(answer.get("nextToken") or "")

    question = tuple(sorted((key, str(value)) for key, value in params.items()))
    rows, has_more = await walk(tokens, question, request.offset, size, page)
    return FetchResult(columns=COLUMNS, rows=[event_row(one) for one in rows], has_more=has_more)
