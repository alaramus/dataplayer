"""Rows into BigQuery by load jobs (D488).

Google is a stub that answers a multipart upload as the real API did on
2026-11-28 and keeps the newline-delimited JSON it was sent; the emulator,
which takes uploads too, loads a table and reads it back at the end.
"""

import json
import uuid
from typing import Any

import httpx
import pytest

from app.adapters.bigquery.adapter import BigqueryAdapter
from app.adapters.bigquery.ids import dataset_id, table_id
from app.adapters.bigquery.loads import readable
from app.adapters.bigquery.options import BigqueryAccount, BigqueryEmulator
from app.adapters.cloud import AccountKind, IssuedSecret, SecretRequest
from app.adapters.fetch import FetchRequest
from app.adapters.relation_changes import (
    CreateRelationRequest,
    NewColumn,
    RelationCreated,
)
from app.adapters.update import InsertRowsRequest, RowsInserted, ValuesRejected
from tests.utils.services import BIGQUERY

P = "project-59ae1631-2b75-4a79-9d1"
DS = "dataplayer_test"


class Cloud:
    async def issue(
        self, account_id: uuid.UUID, kinds: tuple[AccountKind, ...], request: SecretRequest
    ) -> IssuedSecret:
        return IssuedSecret(value="token", expires_at=None, project=P)


class Upload:
    def __init__(self, filename: str, body: bytes) -> None:
        self.filename = filename
        self._body = body

    async def read(self, size: int) -> bytes:
        chunk, self._body = self._body[:size], self._body[size:]
        return chunk


class Google:
    def __init__(self) -> None:
        self.tables: dict[str, dict[str, Any]] = {
            "t": {
                "tableReference": {"projectId": P, "datasetId": DS, "tableId": "t"},
                "type": "TABLE",
                "location": "US",
                "schema": {
                    "fields": [
                        {"name": "id", "type": "INTEGER"},
                        {"name": "doc", "type": "JSON"},
                        {"name": "tags", "type": "STRING", "mode": "REPEATED"},
                    ]
                },
            }
        }
        self.loads: list[tuple[dict[str, Any], list[dict[str, Any]]]] = []
        self.queries: list[str] = []
        self.fail: str | None = None

    def __call__(self, request: httpx.Request) -> httpx.Response:
        url = request.url
        if url.path == f"/upload/bigquery/v2/projects/{P}/jobs":
            assert url.params["uploadType"] == "multipart"
            boundary = request.headers["Content-Type"].split("boundary=")[1]
            parts = request.content.decode().split(f"--{boundary}")
            config = json.loads(parts[1].split("\r\n\r\n", 1)[1])
            data = parts[2].split("\r\n\r\n", 1)[1].rstrip("\r\n")
            records = [json.loads(line) for line in data.split("\n") if line]
            self.loads.append((config, records))
            load = config["configuration"]["load"]
            name = load["destinationTable"]["tableId"]
            if not self.fail and "schema" in load:
                self.tables[name] = {
                    "tableReference": {"projectId": P, "datasetId": DS, "tableId": name},
                    "type": "TABLE",
                    "location": "US",
                    "schema": load["schema"],
                }
            return httpx.Response(200, json={"jobReference": config["jobReference"]})
        path = url.path.removeprefix(f"/bigquery/v2/projects/{P}")
        if path.startswith("/jobs/"):
            done: dict[str, Any] = {"state": "DONE"}
            if self.fail:
                done["errorResult"] = {"reason": "invalid", "message": self.fail}
            return httpx.Response(200, json={"status": done, "statistics": {"load": {"outputRows": "2"}}})
        if path == "/queries":
            self.queries.append(json.loads(request.content)["query"])
            return httpx.Response(200, json={"jobComplete": True, "statementType": "CREATE_TABLE"})
        parts = path.strip("/").split("/")
        if parts[:2] == ["datasets", DS] and len(parts) == 2:
            return httpx.Response(200, json={"location": "US"})
        if parts[:2] == ["datasets", DS] and len(parts) == 4:
            found = self.tables.get(parts[3])
            return httpx.Response(200, json=found) if found else httpx.Response(404, json={})
        if parts[0] == "datasets" and len(parts) == 2:
            return httpx.Response(404, json={})
        raise AssertionError(f"unexpected {request.method} {url}")


def adapter(google: Google) -> BigqueryAdapter:
    return BigqueryAdapter(BigqueryAccount(account=str(uuid.uuid4()), project=P), Cloud(), httpx.MockTransport(google))


@pytest.mark.parametrize(
    ("type_name", "good", "bad"),
    [
        ("INT64", "-42", "4.2"),
        ("NUMERIC", "1.50", "one"),
        ("BOOL", "true", "yes"),
        ("DATE", "2026-11-28", "28.11.2026"),
        ("TIMESTAMP", "2026-11-28 10:00:00 UTC", "soon"),
        ("TIME", "10:11:12", "25:00"),
        ("JSON", '{"a": 1}', "{"),
        ("BYTES", "AP8=", "not base64!"),
    ],
)
def test_a_value_is_checked_as_its_column_reads_it(type_name: str, good: str, bad: str) -> None:
    assert readable(type_name, good) and not readable(type_name, bad)


async def test_a_new_table_and_its_rows_are_one_load_job() -> None:
    google = Google()
    result = await adapter(google).create_relation(
        CreateRelationRequest(
            parent_node_id=dataset_id(P, DS),
            name="made",
            columns=[NewColumn(name="id", type_code="int64"), NewColumn(name="doc", type_code="json")],
            rows=[["1", '{"a": 1}'], ["2", None]],
        )
    )
    assert isinstance(result, RelationCreated) and result.node.id == table_id(P, DS, "made")
    config, records = google.loads[0]
    load = config["configuration"]["load"]
    assert load["writeDisposition"] == "WRITE_EMPTY" and load["createDisposition"] == "CREATE_IF_NEEDED"
    assert load["schema"]["fields"] == [
        {"name": "id", "type": "INTEGER", "mode": "NULLABLE"},
        {"name": "doc", "type": "JSON", "mode": "NULLABLE"},
    ]
    # JSON crosses parsed and NULL is a value left out (checked).
    assert records == [{"id": "1", "doc": {"a": 1}}, {"id": "2"}]
    assert google.queries == []


async def test_values_a_column_cannot_read_are_named_and_nothing_is_sent() -> None:
    google = Google()
    result = await adapter(google).create_relation(
        CreateRelationRequest(
            parent_node_id=dataset_id(P, DS),
            name="made",
            columns=[NewColumn(name="id", type_code="int64")],
            rows=[["1"], ["x"]],
        )
    )
    assert isinstance(result, ValuesRejected) and [(cell.row, cell.value) for cell in result.cells] == [(1, "x")]
    assert google.loads == []


async def test_a_table_with_no_rows_is_made_by_ddl() -> None:
    google = Google()

    def keeping(request: httpx.Request) -> httpx.Response:
        answer = google(request)
        if request.url.path.endswith("/queries"):
            google.tables["empty"] = google.tables["t"]
        return answer

    made = BigqueryAdapter(BigqueryAccount(account=str(uuid.uuid4()), project=P), Cloud(), httpx.MockTransport(keeping))
    result = await made.create_relation(
        CreateRelationRequest(parent_node_id=dataset_id(P, DS), name="empty", columns=[NewColumn(name="id", type_code="int64")])
    )
    assert result.kind == "created"
    assert google.queries == [f"CREATE TABLE `{P}`.`{DS}`.`empty` (`id` INT64)"]
    assert google.loads == []


async def test_a_taken_name_or_an_unknown_type_is_refused() -> None:
    source = adapter(Google())
    with pytest.raises(ValueError, match="already there"):
        await source.create_relation(
            CreateRelationRequest(parent_node_id=dataset_id(P, DS), name="t", columns=[NewColumn(name="id", type_code="int64")])
        )
    with pytest.raises(ValueError, match="Unknown column type"):
        await source.create_relation(
            CreateRelationRequest(parent_node_id=dataset_id(P, DS), name="x", columns=[NewColumn(name="id", type_code="uuid")])
        )


async def test_rows_into_a_table_are_appended_by_a_load() -> None:
    google = Google()
    result = await adapter(google).insert_rows(
        InsertRowsRequest(node_id=table_id(P, DS, "t"), columns=["tags", "id"], rows=[['["a", "b"]', "7"]])
    )
    assert isinstance(result, RowsInserted)
    config, records = google.loads[0]
    load = config["configuration"]["load"]
    assert load["writeDisposition"] == "WRITE_APPEND" and "schema" not in load
    assert records == [{"tags": ["a", "b"], "id": "7"}]
    rejected = await adapter(google).insert_rows(
        InsertRowsRequest(node_id=table_id(P, DS, "t"), columns=["tags"], rows=[["not json"]])
    )
    assert isinstance(rejected, ValuesRejected)


async def test_a_failed_load_is_googles_refusal_in_words() -> None:
    google = Google()
    google.fail = "Error while reading data"
    with pytest.raises(ValueError, match="Error while reading data"):
        await adapter(google).insert_rows(InsertRowsRequest(node_id=table_id(P, DS, "t"), columns=["id"], rows=[["1"]]))


async def test_a_csv_becomes_a_table_of_text() -> None:
    google = Google()
    source = adapter(google)
    result = await source.action("load_csv").perform_with_file(  # type: ignore[attr-defined]
        dataset_id(P, DS), {"name": "", "schema_name": "", "create_schema": False}, Upload("people.csv", b"name,age\nAda,36\n")
    )
    assert result.created_node_id == table_id(P, DS, "people")
    config, records = google.loads[0]
    assert [field["type"] for field in config["configuration"]["load"]["schema"]["fields"]] == ["STRING", "STRING"]
    assert records == [{"name": "Ada", "age": "36"}]


async def test_the_emulator_takes_a_load_and_reads_it_back() -> None:
    source = BigqueryAdapter(BigqueryEmulator(endpoint=BIGQUERY.require(), project="test"))
    name = f"loaded_{uuid.uuid4().hex[:8]}"
    try:
        result = await source.create_relation(
            CreateRelationRequest(
                parent_node_id=dataset_id("test", "shop"),
                name=name,
                columns=[NewColumn(name="id", type_code="int64"), NewColumn(name="s", type_code="text")],
                rows=[["1", "a"], ["2", None]],
            )
        )
        assert isinstance(result, RelationCreated)
        page = await source.fetch(FetchRequest(node_id=table_id("test", "shop", name), limit=10))
        assert sorted(page.rows, key=lambda row: row[0] or "") == [["1", "a"], ["2", None]]
    finally:
        await source.drop_created(table_id("test", "shop", name))
