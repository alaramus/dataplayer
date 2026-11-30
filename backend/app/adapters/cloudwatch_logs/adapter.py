"""CloudWatch Logs as a read-only source: a region's log groups and CloudTrail's
event history as rows (D505).

The catalog is reports (D55): the trail of who did what, and a section with
each log group of the region. Nothing here writes.
"""

from typing import Any
from urllib.parse import quote, unquote

from app.adapters.aws_api import AwsApi, Words
from app.adapters.catalog import CatalogNode, ReportNode
from app.adapters.cloudwatch_logs import events, trail
from app.adapters.cloudwatch_logs.options import CloudwatchLogsOptions
from app.adapters.content import NodeRepresentation
from app.adapters.fetch import FetchRequest, FetchResult
from app.adapters.page_tokens import Tokens
from app.adapters.protocol import AdapterError, ConnectionCheckResult, NodeNotFound
from app.adapters.registry import AdapterContext, CatalogFace, register
from app.adapters.words import worded_titles
from app.core.translation import N_, say

TRAIL_ID = "trail"
GROUPS_ID = "groups"
GROUP_PREFIX = "group:"
# The log groups of a region listed at most.
GROUPS_AT_MOST = 2000
_TABLE = NodeRepresentation(kind="table", title=N_("View as table"))

WORDS = Words(
    denied=N_("AWS denied this; the account needs CloudWatchLogsReadOnlyAccess, and AWSCloudTrail_ReadOnlyAccess for the trail"),
    missing=N_("There is no such log group in this region"),
    bad_request=N_("CloudWatch Logs refused this filter"),
    refused=N_("CloudWatch Logs refused the request"),
)


class CloudwatchLogsAdapter:
    def __init__(self, options: CloudwatchLogsOptions, context: AdapterContext, api: AwsApi | None = None) -> None:
        self._api = api or AwsApi(options.account, options.region, WORDS, context.cloud)
        self._tokens = Tokens()

    def connection_string(self) -> str:
        return "https://logs.amazonaws.com"

    @classmethod
    def draft_connection_string(cls, options: dict[str, Any]) -> str | None:
        return "https://logs.amazonaws.com"

    async def check_connection(self) -> ConnectionCheckResult:
        try:
            await self._api.call("logs", "describe_log_groups", {"limit": 1})
            region = await self._api.region()
        except AdapterError as failure:
            return ConnectionCheckResult(ok=False, message=failure.message, error_kind=failure.error_kind)
        return ConnectionCheckResult(ok=True, message=say("Reads the logs of {region}", region=region))

    async def _groups(self) -> list[str]:
        names: list[str] = []
        token = ""
        while len(names) < GROUPS_AT_MOST:
            params: dict[str, Any] = {"limit": 50} | ({"nextToken": token} if token else {})
            answer = await self._api.call("logs", "describe_log_groups", params)
            names += [str(one.get("logGroupName")) for one in answer.get("logGroups") or [] if one.get("logGroupName")]
            token = str(answer.get("nextToken") or "")
            if not token:
                break
        return names[:GROUPS_AT_MOST]

    async def list_children(self, node_id: str | None) -> list[CatalogNode]:
        if node_id is None or node_id == "":
            return [
                _report(TRAIL_ID, say("CloudTrail events"), say("Who did what in the region: management events of the last 90 days")),
                ReportNode(
                    id=GROUPS_ID,
                    name=say("Log groups"),
                    description=say("Each log group of the region, its events oldest first"),
                    has_children=True,
                    representations=[],
                ),
            ]
        if node_id == GROUPS_ID:
            return [_report(f"{GROUP_PREFIX}{quote(name, safe='')}", name, None) for name in sorted(await self._groups())]
        if node_id == TRAIL_ID or node_id.startswith(GROUP_PREFIX):
            return []
        raise NodeNotFound(node_id)

    async def fetch(self, request: FetchRequest) -> FetchResult:
        node_id = request.node_id
        if node_id == TRAIL_ID:
            return await trail.read_page(self._api, self._tokens, request)
        if node_id.startswith(GROUP_PREFIX):
            group = unquote(node_id[len(GROUP_PREFIX) :])
            if not group:
                raise NodeNotFound(node_id)
            return await events.read_page(self._api, self._tokens, group, request)
        raise NodeNotFound(node_id)

    async def aclose(self) -> None:
        return None


def _report(node_id: str, name: str, description: str | None) -> ReportNode:
    return ReportNode(
        id=node_id,
        name=name,
        description=description,
        has_children=False,
        representations=worded_titles([_TABLE]),
    )


@register(
    name="cloudwatch-logs",
    title=N_("CloudWatch Logs"),
    category="logs",
    description=N_(
        "The log groups of an AWS region as rows, filtered by time, stream and words "
        "in the message, and CloudTrail's event history of who did what. Signs in "
        "with an AWS account; nothing is written."
    ),
    options_schema=CloudwatchLogsOptions,
    adapter_class=CloudwatchLogsAdapter,
    faces=(
        CatalogFace(
            key="cloudwatch-logs",
            title=N_("CloudWatch Logs"),
            note=N_(
                "Events are read with FilterLogEvents and CloudTrail's LookupEvents, "
                "which bill no data scanned; Logs Insights, which bills by the "
                "gigabyte, is not used."
            ),
            note_link="https://docs.aws.amazon.com/AmazonCloudWatch/latest/logs/WhatIsCloudWatchLogs.html",
        ),
    ),
)
def _build(options: CloudwatchLogsOptions, context: AdapterContext) -> CloudwatchLogsAdapter:
    return CloudwatchLogsAdapter(options, context)
