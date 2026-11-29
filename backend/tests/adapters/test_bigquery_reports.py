"""BigQuery's System reports, search, export and metrics (D487).

Google is a stub answering as the real API did on 2026-11-28: `jobs.list`,
`datasets.list` and `datasets.get`, `tables.list` with `totalItems`,
`tabledata.list` and the query API paged by `pageToken`.
"""

import json
import uuid
from typing import Any

import httpx
import pytest

from app.adapters.bigquery.adapter import BigqueryAdapter
from app.adapters.bigquery.ids import dataset_id, project_id, table_id
from app.adapters.bigquery.options import BigqueryAccount
from app.adapters.bigquery.reports import SECTION_ID, job_row
from app.adapters.cloud import AccountKind, IssuedSecret, SecretRequest
from app.adapters.export import ExportRequest
from app.adapters.fetch import FetchRequest, ScalarFilter, Sort
from app.adapters.protocol import AdapterError
from app.adapters.search import NodeSearchRequest, SearchBounds

P = "project-59ae1631-2b75-4a79-9d1"
DS = "dataplayer_test"

JOB = {
    "jobReference": {"projectId": P, "jobId": "job_a", "location": "US"},
    "configuration": {"jobType": "QUERY"},
    "status": {"state": "DONE"},
    "user_email": "dataplayer@example.iam.gserviceaccount.com",
    "statistics": {
        "creationTime": "1795896474626",
        "startTime": "1795896474742",
        "endTime": "1795896476326",
        "totalBytesProcessed": "1332943",
        "totalSlotMs": "1500",
        "query": {"statementType": "SELECT", "totalBytesBilled": "10485760", "cacheHit": False},
    },
}
FAILED = {
    **JOB,
    "jobReference": {"projectId": P, "jobId": "job_b", "location": "EU"},
    "status": {"state": "DONE", "errorResult": {"reason": "invalidQuery", "message": "Syntax error"}},
    "statistics": {"startTime": "1795896400000", "endTime": "1795896400500", "query": {}},
}
FIELDS = [{"name": "id", "type": "INTEGER"}, {"name": "s", "type": "STRING"}]


class Cloud:
    async def issue(
        self, account_id: uuid.UUID, kinds: tuple[AccountKind, ...], request: SecretRequest
    ) -> IssuedSecret:
        return IssuedSecret(value="token", expires_at=None, project=P)


class Google:
    def __init__(self) -> None:
        self.all_users_refused = False
        self.asked: list[str] = []
        self.dry_bytes = "0"
        self.queries: list[dict[str, Any]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/bigquery/v2/projects/")
        self.asked.append(f"{request.method} {path}")
        params = request.url.params
        if path == f"{P}/jobs":
            if params.get("allUsers") and self.all_users_refused:
                return httpx.Response(403, json={"error": {"errors": [{"reason": "accessDenied"}]}})
            if params.get("pageToken"):
                return httpx.Response(200, json={"jobs": [FAILED]})
            return httpx.Response(200, json={"jobs": [JOB], "nextPageToken": "more"})
        if path.endswith("/datasets"):
            project = path.split("/")[0]
            names = [DS, "other"] if project == P else ["samples"]
            return httpx.Response(200, json={"datasets": [{"datasetReference": {"datasetId": n}} for n in names]})
        parts = path.split("/")
        if len(parts) == 3 and parts[1] == "datasets":
            return httpx.Response(
                200,
                json={"location": "US", "defaultTableExpirationMs": "259200000", "creationTime": "1795878926452"},
            )
        if len(parts) == 4 and parts[3] == "tables":
            tables = {DS: ["t", "orders"], "other": [], "samples": ["shakespeare"]}[parts[2]]
            return httpx.Response(
                200,
                json={
                    "tables": [{"tableReference": {"tableId": n}, "type": "TABLE"} for n in tables],
                    "totalItems": len(tables),
                },
            )
        if len(parts) == 5 and parts[3] == "tables":
            return httpx.Response(
                200,
                json={
                    "tableReference": {"projectId": P, "datasetId": parts[2], "tableId": parts[4]},
                    "type": "TABLE",
                    "location": "US",
                    "schema": {"fields": [*FIELDS, {"name": "arr", "type": "STRING", "description": "the tags"}]},
                },
            )
        if len(parts) == 6 and parts[5] == "data":
            if params.get("pageToken"):
                return httpx.Response(200, json={"rows": [{"f": [{"v": "3"}, {"v": "c"}, {"v": "z"}]}]})
            return httpx.Response(
                200,
                json={
                    "rows": [{"f": [{"v": "1"}, {"v": "a"}, {"v": "x"}]}, {"f": [{"v": "2"}, {"v": None}, {"v": "y"}]}],
                    "pageToken": "next",
                },
            )
        if path == f"{P}/queries" and request.method == "POST":
            body = json.loads(request.content)
            self.queries.append(body)
            if body.get("dryRun"):
                return httpx.Response(200, json={"totalBytesProcessed": self.dry_bytes, "statementType": "SELECT"})
            return httpx.Response(
                200,
                json={
                    "jobComplete": True,
                    "jobReference": {"jobId": "q1", "location": "US"},
                    "schema": {"fields": [{"name": "s", "type": "STRING"}, {"name": "id", "type": "INTEGER"}]},
                    "rows": [{"f": [{"v": "a"}, {"v": "1"}]}],
                    "pageToken": "p2",
                },
            )
        if path == f"{P}/queries/q1":
            return httpx.Response(200, json={"jobComplete": True, "rows": [{"f": [{"v": "b"}, {"v": "2"}]}]})
        raise AssertionError(f"unexpected {request.method} {request.url}")


def adapter(google: Google, **options: Any) -> BigqueryAdapter:
    return BigqueryAdapter(
        BigqueryAccount(account=str(uuid.uuid4()), project=P, **options), Cloud(), httpx.MockTransport(google)
    )


def test_a_job_is_one_row_of_what_it_did() -> None:
    assert job_row(JOB) == [
        "2026-11-28T20:07:54.742000Z",
        "QUERY",
        "DONE",
        "dataplayer@example.iam.gserviceaccount.com",
        "SELECT",
        "1.584",
        "1332943",
        "10485760",
        "1500",
        "false",
        None,
        "US",
        "job_a",
    ]
    assert job_row(FAILED)[10] == "Syntax error"


async def test_the_system_section_comes_before_the_projects() -> None:
    source = adapter(Google(), more_projects="bigquery-public-data")
    roots = await source.list_children(None)
    assert [(node.kind, node.name) for node in roots] == [
        ("report", "System"),
        ("directory", P),
        ("directory", "bigquery-public-data"),
    ]
    reports = await source.list_children(SECTION_ID)
    assert [node.name for node in reports] == ["Jobs", "Datasets", "Locations"]
    assert [node.name for node in await source.path_to(f"{SECTION_ID}/jobs")] == ["System", "Jobs"]
    assert await source.available(f"{SECTION_ID}/jobs") == []


async def test_jobs_are_read_for_every_user_or_the_accounts_own() -> None:
    google = Google()
    page = await adapter(google).fetch(FetchRequest(node_id=f"{SECTION_ID}/jobs", limit=10))
    # Newest first, both pages read.
    assert [row[-1] for row in page.rows] == ["job_a", "job_b"]
    google = Google()
    google.all_users_refused = True
    page = await adapter(google).fetch(
        FetchRequest(node_id=f"{SECTION_ID}/jobs", filters=[ScalarFilter(column="location", op="eq", value="EU")])
    )
    assert [row[-1] for row in page.rows] == ["job_b"]


async def test_datasets_are_described_and_locations_listed() -> None:
    source = adapter(Google())
    page = await source.fetch(
        FetchRequest(node_id=f"{SECTION_ID}/datasets", sort=[Sort(column="tables", descending=True)])
    )
    assert page.rows[0][:5] == [P, DS, "US", "2", "3"]
    assert page.rows[1][3] == "0"
    locations = await source.fetch(
        FetchRequest(node_id=f"{SECTION_ID}/locations", filters=[ScalarFilter(column="kind", op="eq", value="Multi-region")])
    )
    assert [row[0] for row in locations.rows] == ["US", "EU"]


async def test_names_are_found_by_walking_the_free_lists() -> None:
    source = adapter(Google(), more_projects="bigquery-public-data")
    found = await source.search_nodes(NodeSearchRequest(query="shakespeare"))
    assert [(match.node.name, match.location) for match in found.matches] == [
        ("shakespeare", "bigquery-public-data.samples")
    ]
    inside = await source.search_nodes(NodeSearchRequest(node_id=dataset_id(P, DS), query="ord"))
    assert [match.node.name for match in inside.matches] == ["orders"]
    datasets = await source.search_nodes(NodeSearchRequest(node_id=project_id(P), query="other"))
    assert [match.node.kind for match in datasets.matches] == ["schema"]
    reports = await source.search_nodes(NodeSearchRequest(node_id=SECTION_ID, query="jobs"))
    assert [match.node.name for match in reports.matches] == ["Jobs"]
    with pytest.raises(ValueError):
        await source.search_nodes(NodeSearchRequest(node_id=table_id(P, DS, "t"), query="x"))


async def test_a_walk_the_clock_stops_says_so() -> None:
    found = await adapter(Google()).search_nodes(NodeSearchRequest(query="t"), SearchBounds.within(0))
    assert not found.complete and found.notice is not None and "Time ran out" in found.notice


async def test_columns_are_searched_among_the_tables_described() -> None:
    source = adapter(Google())
    assert (await source.search_columns(NodeSearchRequest(query="arr"))).matches == []
    await source.relation_model(table_id(P, DS, "t"))
    found = await source.search_columns(NodeSearchRequest(query="tags"))
    assert [(match.node.name, match.excerpt) for match in found.matches] == [("t", "arr: the tags")]


async def test_names_are_kept_dataset_by_dataset() -> None:
    names = []
    async for batch in adapter(Google()).enumerate_names(100, SearchBounds.within(10)):
        names += [name.node.name for name in batch.names]
    assert names == [DS, "t", "orders", "other"]
    capped = []
    async for batch in adapter(Google()).enumerate_names(2, SearchBounds.within(10)):
        capped += [(name.node.name, batch.notice) for name in batch.names] or [(None, batch.notice)]
    assert [name for name, _ in capped if name] == [DS, "t"]


async def test_an_unfiltered_export_reads_every_free_page() -> None:
    google = Google()
    rows = [
        row async for batch in adapter(google).export_rows(ExportRequest(node_id=table_id(P, DS, "t"), columns=["s", "id"])) for row in batch.rows
    ]
    assert rows == [["a", "1"], [None, "2"], ["c", "3"]]
    assert google.queries == []


async def test_a_filtered_export_is_the_grids_query_through_the_guard() -> None:
    google = Google()
    request = ExportRequest(
        node_id=table_id(P, DS, "t"), columns=["id", "s"], filters=[ScalarFilter(column="id", op="gt", value="0")]
    )
    rows = [row async for batch in adapter(google).export_rows(request) for row in batch.rows]
    assert rows == [["1", "a"], ["2", "b"]]
    assert google.queries[1]["maximumBytesBilled"] == str(10**10)
    google = Google()
    google.dry_bytes = str(2 * 1024**3)
    with pytest.raises(ValueError, match="Downloading every row"):
        async for _ in adapter(google).export_rows(request):
            pass
    google.dry_bytes = str(20 * 1024**3)
    with pytest.raises(AdapterError, match="ceiling"):
        async for _ in adapter(google).export_rows(request):
            pass


async def test_a_reports_export_is_what_the_grid_shows() -> None:
    rows = [
        row
        async for batch in adapter(Google()).export_rows(
            ExportRequest(node_id=f"{SECTION_ID}/locations", columns=["kind", "location"], filters=[ScalarFilter(column="location", op="eq", value="EU")])
        )
        for row in batch.rows
    ]
    assert rows == [["Multi-region", "EU"]]


async def test_metrics_are_the_last_hours_jobs() -> None:
    samples = {(one.metric, one.field, one.label): one.value for one in await adapter(Google()).metric_samples()}
    assert samples[("jobs", "done", "")] == 1 and samples[("jobs", "failed", "")] == 1
    assert samples[("bytes", "billed", "")] == 10485760
    assert samples[("slots", "seconds", "")] == 1.5
    assert samples[("users", "jobs", "dataplayer@example.iam.gserviceaccount.com")] == 2
    assert BigqueryAdapter.metric_presets()[0].key == "bigquery-jobs"
