"""Cloud Logging as a read-only source: a project's log entries as rows (D497).

The catalog is reports (D55): every entry, the audit log, and a section with
each log of the project. Nothing here writes.
"""

from typing import Any
from urllib.parse import quote, unquote

import httpx

from app.adapters.catalog import CatalogNode, ReportNode
from app.adapters.cloud_logging.entries import (
    AUDIT,
    ENTRIES,
    audit_filter,
    log_filter,
    log_id,
    read_page,
)
from app.adapters.cloud_logging.options import CloudLoggingOptions
from app.adapters.cloud_logging.session import CloudLoggingSession
from app.adapters.content import NodeRepresentation
from app.adapters.fetch import FetchRequest, FetchResult
from app.adapters.page_tokens import Tokens
from app.adapters.protocol import AdapterError, ConnectionCheckResult, NodeNotFound
from app.adapters.registry import AdapterContext, register
from app.adapters.words import worded_titles
from app.core.translation import N_, say

ENTRIES_ID = "entries"
AUDIT_ID = "audit"
LOGS_ID = "logs"
LOG_PREFIX = "log:"
_TABLE = NodeRepresentation(kind="table", title=N_("View as table"))


class CloudLoggingAdapter:
    def __init__(
        self,
        options: CloudLoggingOptions,
        context: AdapterContext,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._session = CloudLoggingSession(options, context.cloud, transport)
        self._tokens = Tokens()

    def connection_string(self) -> str:
        return "https://logging.googleapis.com"

    @classmethod
    def draft_connection_string(cls, options: dict[str, Any]) -> str | None:
        return "https://logging.googleapis.com"

    async def check_connection(self) -> ConnectionCheckResult:
        try:
            project = await self._session.project()
            await self._session.call("GET", f"/projects/{project}/logs", params={"pageSize": 1})
        except AdapterError as failure:
            return ConnectionCheckResult(ok=False, message=failure.message, error_kind=failure.error_kind)
        return ConnectionCheckResult(ok=True, message=say("Reads the logs of {project}", project=project))

    async def list_children(self, node_id: str | None) -> list[CatalogNode]:
        if node_id is None or node_id == "":
            return [
                _report(ENTRIES_ID, say("Entries"), say("Every entry of every log, newest first")),
                _report(AUDIT_ID, say("Audit log"), say("Who did what: admin activity, data access, system events")),
                ReportNode(
                    id=LOGS_ID,
                    name=say("Logs of the project"),
                    description=say("Each log of the project on its own"),
                    has_children=True,
                    representations=[],
                ),
            ]
        if node_id == LOGS_ID:
            return [
                _report(f"{LOG_PREFIX}{quote(name, safe='')}", log_id(name), None)
                for name in sorted(await self._session.logs(), key=log_id)
            ]
        if node_id in (ENTRIES_ID, AUDIT_ID) or node_id.startswith(LOG_PREFIX):
            return []
        raise NodeNotFound(node_id)

    async def fetch(self, request: FetchRequest) -> FetchResult:
        node_id = request.node_id
        if node_id == ENTRIES_ID:
            return await read_page(self._session, self._tokens, request, ENTRIES, [])
        if node_id == AUDIT_ID:
            project = await self._session.project()
            return await read_page(self._session, self._tokens, request, AUDIT, [audit_filter(project)])
        if node_id.startswith(LOG_PREFIX):
            full = unquote(node_id[len(LOG_PREFIX) :])
            project = await self._session.project()
            if not full.startswith(f"projects/{project}/logs/"):
                raise NodeNotFound(node_id)
            return await read_page(self._session, self._tokens, request, ENTRIES, [log_filter(project, full)])
        raise NodeNotFound(node_id)

    async def aclose(self) -> None:
        await self._session.aclose()


def _report(node_id: str, name: str, description: str | None) -> ReportNode:
    return ReportNode(
        id=node_id,
        name=name,
        description=description,
        has_children=False,
        representations=worded_titles([_TABLE]),
    )


@register(
    name="cloud-logging",
    title=N_("Cloud Logging"),
    category="logs",
    description=N_(
        "The log entries of a Google Cloud project as rows: every log, each log "
        "on its own, and the audit log of who did what, filtered by time, "
        "severity, resource and text. Signs in with a Google Cloud account; "
        "nothing is written."
    ),
    options_schema=CloudLoggingOptions,
    adapter_class=CloudLoggingAdapter,
)
def _build(options: CloudLoggingOptions, context: AdapterContext) -> CloudLoggingAdapter:
    return CloudLoggingAdapter(options, context)
