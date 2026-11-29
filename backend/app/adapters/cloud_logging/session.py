"""Cloud Logging's API v2 on the shared Google REST session (D497)."""

from typing import Any

import httpx

from app.adapters.cloud import CloudAccess
from app.adapters.cloud_logging.options import CloudLoggingOptions
from app.adapters.google_rest import GoogleRest, Words
from app.core.translation import N_

API = "https://logging.googleapis.com/v2"
# The logs of a project listed at most: more is a project nobody reads by name.
LOGS_AT_MOST = 2000

WORDS = Words(
    timeout=N_("Cloud Logging did not answer in time"),
    network=N_("Cloud Logging could not be reached; check the network"),
    not_json=N_("Cloud Logging did not answer with JSON"),
    denied=N_("Google denied this; the account needs Logs Viewer, and Private Logs Viewer for data access"),
    missing=N_("There is no such project, or it keeps no logs"),
    bad_request=N_("Cloud Logging refused this filter"),
    refused=N_("Cloud Logging refused the request"),
)


class CloudLoggingSession(GoogleRest):
    def __init__(
        self,
        options: CloudLoggingOptions,
        cloud: CloudAccess | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        super().__init__(API, options.account, options.project, WORDS, cloud, transport)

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
