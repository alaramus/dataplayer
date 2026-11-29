"""What a BigQuery connection gains when it allows paid queries (D490).

Google is a stub that answers INFORMATION_SCHEMA as the real API did on
2026-11-29 (every such query billed 10 MB) and counts what was run.
"""

import json
import uuid
from typing import Any

import httpx
import pytest

from app.adapters.bigquery.adapter import BigqueryAdapter
from app.adapters.bigquery.ids import dataset_id, member_id, table_id
from app.adapters.bigquery.options import BigqueryAccount
from app.adapters.bigquery.reports import SECTION_ID
from app.adapters.cloud import AccountKind, IssuedSecret, SecretRequest
from app.adapters.content import ContentRequest, SqlContent
from app.adapters.export import ExportCostQuestion, ExportRequest
from app.adapters.fetch import FetchRequest, ScalarFilter
from app.adapters.search import NodeSearchRequest
from app.connectors.routes import _cost_question

P = "project-59ae1631-2b75-4a79-9d1"
DS = "dataplayer_test"
MIB10 = str(10 * 1024 * 1024)


class Cloud:
    async def issue(
        self, account_id: uuid.UUID, kinds: tuple[AccountKind, ...], request: SecretRequest
    ) -> IssuedSecret:
        return IssuedSecret(value="token", expires_at=None, project=P)


def _answer(fields: list[str], rows: list[list[Any]]) -> dict[str, Any]:
    return {
        "jobComplete": True,
        "jobReference": {"jobId": "q", "location": "US"},
        "schema": {"fields": [{"name": name, "type": "STRING"} for name in fields]},
        "rows": [{"f": [{"v": value} for value in row]} for row in rows],
        "totalBytesBilled": MIB10,
    }


class Google:
    def __init__(self, dry_bytes: str = MIB10) -> None:
        self.dry_bytes = dry_bytes
        self.run: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix(f"/bigquery/v2/projects/{P}")
        if path == "/queries":
            body = json.loads(request.content)
            sql = body["query"]
            if body.get("dryRun"):
                return httpx.Response(200, json={"totalBytesProcessed": self.dry_bytes, "statementType": "SELECT"})
            self.run.append(sql)
            if "INFORMATION_SCHEMA.TABLES" in sql and "COLUMNS" not in sql:
                return httpx.Response(200, json=_answer(["ddl"], [["CREATE TABLE `p.d.t`\n(\n  id INT64\n);"]]))
            if "INFORMATION_SCHEMA.ROUTINES" in sql:
                return httpx.Response(200, json=_answer(["ddl"], [["CREATE FUNCTION kept(x INT64) AS (x);"]]))
            if "INFORMATION_SCHEMA.COLUMNS" in sql:
                return httpx.Response(
                    200,
                    json=_answer(
                        ["table_catalog", "table_schema", "table_name", "table_type", "column_name"],
                        [[P, DS, "t", "BASE TABLE", "arr"], [P, DS, "v", "VIEW", "my_arr"], [P, "other", "x", "BASE TABLE", "arr"]],
                    ),
                )
            if "JOBS_BY_PROJECT" in sql:
                return httpx.Response(
                    200,
                    json=_answer(
                        ["created", "kind", "state", "user", "statement", "seconds", "bytes_processed", "bytes_billed", "slot_ms", "cache", "error", "id"],
                        [
                            ["2026-11-29T10:00:00Z", "QUERY", "DONE", "a@x", "SELECT", "1.5", "10", MIB10, "5", "false", None, "j1"],
                            ["2026-11-28T10:00:00Z", "LOAD", "DONE", "b@x", None, "2", "0", "0", "0", None, None, "j2"],
                        ],
                    ),
                )
            raise AssertionError(sql)
        if path == "/datasets":
            return httpx.Response(200, json={"datasets": [{"datasetReference": {"datasetId": DS}}]})
        if path == f"/datasets/{DS}":
            return httpx.Response(200, json={"location": "US"})
        if path == f"/datasets/{DS}/tables/t":
            return httpx.Response(
                200,
                json={
                    "tableReference": {"projectId": P, "datasetId": DS, "tableId": "t"},
                    "type": "TABLE",
                    "location": "US",
                    "schema": {"fields": [{"name": "id", "type": "INTEGER"}]},
                },
            )
        if path == f"/datasets/{DS}/routines/add_one":
            return httpx.Response(
                200,
                json={
                    "routineReference": {"routineId": "add_one"},
                    "routineType": "SCALAR_FUNCTION",
                    "language": "SQL",
                    "definitionBody": "x + 1",
                },
            )
        raise AssertionError(f"unexpected {request.method} {request.url}")


def adapter(google: Google, *, paid: bool = True, **options: Any) -> BigqueryAdapter:
    return BigqueryAdapter(
        BigqueryAccount(account=str(uuid.uuid4()), project=P, paid_conveniences=paid, **options),
        Cloud(),
        httpx.MockTransport(google),
    )


def test_paid_queries_are_off_until_allowed() -> None:
    assert BigqueryAccount(account=str(uuid.uuid4())).paid_conveniences is False


async def test_the_paid_reports_are_listed_only_where_allowed() -> None:
    names = [node.name for node in await adapter(Google()).list_children(SECTION_ID)]
    assert names == ["Jobs", "Datasets", "Locations", "Jobs, 30 days", "Table storage"]
    free = [node.name for node in await adapter(Google(), paid=False).list_children(SECTION_ID)]
    assert free == ["Jobs", "Datasets", "Locations"]


async def test_a_paid_report_asks_above_the_threshold_and_serves_its_filters_from_one_read() -> None:
    google = Google(dry_bytes=str(2 * 1024**3))
    source = adapter(google)
    node = f"{SECTION_ID}/jobs-30-days"
    asked = await source.fetch(FetchRequest(node_id=node))
    assert asked.rows == [] and asked.cost is not None and asked.cost.question is not None
    assert google.run == []
    read = await source.fetch(FetchRequest(node_id=node, spend_bytes=asked.cost.bytes))
    assert [row[-1] for row in read.rows] == ["j1", "j2"]
    narrowed = await source.fetch(
        FetchRequest(node_id=node, filters=[ScalarFilter(column="kind", op="eq", value="LOAD")])
    )
    assert [row[-1] for row in narrowed.rows] == ["j2"]
    assert len(google.run) == 1 and "`region-us`.INFORMATION_SCHEMA.JOBS_BY_PROJECT" in google.run[0]


async def test_the_ddl_is_the_one_bigquery_keeps_where_allowed() -> None:
    google = Google()
    kept = await adapter(google).read_content(ContentRequest(node_id=table_id(P, DS, "t"), representation="sql"))
    assert isinstance(kept, SqlContent) and kept.text.startswith("CREATE TABLE `p.d.t`") and kept.notice is None
    routine = await adapter(google).read_content(
        ContentRequest(node_id=member_id(P, DS, "routines", "add_one"), representation="sql")
    )
    assert isinstance(routine, SqlContent) and routine.text.startswith("CREATE FUNCTION kept")
    # Above the question threshold nobody is asked: the DDL is written here,
    # with no notice, as PostgreSQL's is.
    written = await adapter(Google(dry_bytes=str(2 * 1024**3))).read_content(
        ContentRequest(node_id=table_id(P, DS, "t"), representation="sql")
    )
    assert isinstance(written, SqlContent) and written.text.startswith("CREATE TABLE `project-")
    free = await adapter(Google(), paid=False).read_content(ContentRequest(node_id=table_id(P, DS, "t"), representation="sql"))
    assert isinstance(free, SqlContent) and free.notice is None and "`project-" in free.text


async def test_a_column_is_searched_in_every_table_where_allowed() -> None:
    google = Google()
    found = await adapter(google).search_columns(NodeSearchRequest(node_id=dataset_id(P, DS), query="arr"))
    assert [(match.node.name, match.node.kind, match.excerpt) for match in found.matches] == [
        ("t", "table", "arr"),
        ("v", "view", "my_arr"),
    ]
    assert "STRPOS(LOWER(c.column_name), @w0)" in google.run[0]
    free = await adapter(Google(), paid=False).search_columns(NodeSearchRequest(query="arr"))
    assert free.matches == []


async def test_a_download_above_the_threshold_asks_where_allowed_and_is_refused_where_not() -> None:
    request = ExportRequest(
        node_id=table_id(P, DS, "t"), columns=["id"], filters=[ScalarFilter(column="id", op="gt", value="0")]
    )
    with pytest.raises(ExportCostQuestion) as asked:
        async for _ in adapter(Google(dry_bytes=str(2 * 1024**3))).export_rows(request):
            pass
    assert asked.value.bytes == 2 * 1024**3 and "Downloading every row would read" in asked.value.message
    with pytest.raises(ValueError, match="filter it more"):
        async for _ in adapter(Google(dry_bytes=str(2 * 1024**3)), paid=False).export_rows(request):
            pass
    answer = _cost_question(asked.value)
    assert answer.status_code == 409 and answer.detail["error_kind"] == "cost"
    assert answer.detail["spend_bytes"] == 2 * 1024**3
