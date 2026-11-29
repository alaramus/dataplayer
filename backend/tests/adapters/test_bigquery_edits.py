"""Rows edited in the BigQuery grid, for a table with a declared key (D491).

Google is a stub that keeps the scripts it is sent and answers a job as the
real API did on 2026-11-29: a failed `ASSERT` ends the job with its message
and Google rolls the transaction back.
"""

import json
import uuid
from typing import Any

import httpx
import pytest

from app.adapters.bigquery.adapter import BigqueryAdapter
from app.adapters.bigquery.edits import GONE
from app.adapters.bigquery.ids import table_id
from app.adapters.bigquery.options import BigqueryAccount
from app.adapters.cloud import AccountKind, IssuedSecret, SecretRequest
from app.adapters.fetch import FetchRequest
from app.adapters.update import (
    CellEdit,
    CellsRejected,
    DeleteRowsRequest,
    InsertRowRequest,
    InsertValue,
    RowConflict,
    RowEdit,
    UpdateCellRequest,
    UpdateCellsRequest,
)

P = "project-59ae1631-2b75-4a79-9d1"
DS = "dataplayer_test"
KEYED = table_id(P, DS, "keyed")


class Cloud:
    async def issue(
        self, account_id: uuid.UUID, kinds: tuple[AccountKind, ...], request: SecretRequest
    ) -> IssuedSecret:
        return IssuedSecret(value="token", expires_at=None, project=P)


def _table(name: str, key: list[str] | None) -> dict[str, Any]:
    body: dict[str, Any] = {
        "tableReference": {"projectId": P, "datasetId": DS, "tableId": name},
        "type": "TABLE",
        "location": "US",
        "schema": {
            "fields": [
                {"name": "id", "type": "INTEGER"},
                {"name": "name", "type": "STRING"},
                {"name": "at", "type": "TIMESTAMP"},
                {"name": "tags", "type": "STRING", "mode": "REPEATED"},
            ]
        },
    }
    if key is not None:
        body["tableConstraints"] = {"primaryKey": {"columns": key}}
    return body


class Google:
    def __init__(self, dry_bytes: str = "22") -> None:
        self.dry_bytes = dry_bytes
        self.scripts: list[tuple[str, dict[str, Any]]] = []
        self.fail: str | None = None
        self.loads = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        url = request.url
        if url.path.startswith("/upload/"):
            self.loads += 1
            boundary = request.headers["Content-Type"].split("boundary=")[1]
            config = json.loads(request.content.decode().split(f"--{boundary}")[1].split("\r\n\r\n", 1)[1])
            return httpx.Response(200, json={"jobReference": config["jobReference"]})
        path = url.path.removeprefix(f"/bigquery/v2/projects/{P}")
        if path == "/jobs" and request.method == "POST":
            body = json.loads(request.content)
            configuration = body["configuration"]
            if configuration.get("dryRun"):
                return httpx.Response(200, json={"statistics": {"totalBytesProcessed": self.dry_bytes}})
            query = configuration["query"]
            params = {one["name"]: one["parameterValue"].get("value") for one in query.get("queryParameters", [])}
            self.scripts.append((query["query"], params))
            return httpx.Response(200, json={"jobReference": body["jobReference"]})
        if path.startswith("/queries/"):
            return httpx.Response(200, json={"jobComplete": True})
        if path.startswith("/jobs/"):
            status: dict[str, Any] = {"state": "DONE"}
            if self.fail:
                status["errorResult"] = {"reason": "invalidQuery", "message": self.fail}
            return httpx.Response(200, json={"status": status, "statistics": {"load": {"outputRows": "1"}}})
        if path == f"/datasets/{DS}/tables/keyed":
            return httpx.Response(200, json=_table("keyed", ["id"]))
        if path == f"/datasets/{DS}/tables/plain":
            return httpx.Response(200, json=_table("plain", None))
        if path.endswith("/data"):
            return httpx.Response(
                200,
                json={
                    "rows": [
                        {"f": [{"v": "1"}, {"v": "a"}, {"v": "1795860672000000"}, {"v": []}]},
                        {"f": [{"v": "2"}, {"v": None}, {"v": None}, {"v": []}]},
                    ],
                    "totalRows": "2",
                },
            )
        raise AssertionError(f"unexpected {request.method} {url}")


def adapter(google: Google, *, paid: bool = True) -> BigqueryAdapter:
    return BigqueryAdapter(
        BigqueryAccount(account=str(uuid.uuid4()), project=P, paid_conveniences=paid),
        Cloud(),
        httpx.MockTransport(google),
    )


async def _handles(source: BigqueryAdapter) -> list[str]:
    page = await source.fetch(FetchRequest(node_id=KEYED))
    return [handle or "" for handle in page.row_handles]


async def test_a_keyed_table_is_edited_in_the_grid_only_where_paid_queries_are_allowed() -> None:
    page = await adapter(Google()).fetch(FetchRequest(node_id=KEYED))
    assert page.update_supported and page.delete_supported and page.insert_supported
    assert {column.name: column.editable for column in page.columns} == {
        "id": False,
        "name": True,
        "at": True,
        "tags": False,
    }
    assert json.loads(page.row_handles[0] or "") == [["1"], ["1", "a", "2026-11-28T10:11:12Z", "[]"]]
    free = await adapter(Google(), paid=False).fetch(FetchRequest(node_id=KEYED))
    assert not free.update_supported and free.update_reason is not None and "console" in free.update_reason
    plain = await adapter(Google()).fetch(FetchRequest(node_id=table_id(P, DS, "plain")))
    assert not plain.update_supported and "primary key" in (plain.update_reason or "")


async def test_a_batch_is_one_script_in_one_transaction_with_its_rows_asserted() -> None:
    google = Google()
    source = adapter(google)
    first, second = await _handles(source)
    result = await source.update_cells(
        UpdateCellsRequest(
            node_id=KEYED,
            rows=[
                RowEdit(row_handle=first, cells=[CellEdit(column="name", value="b")]),
                RowEdit(row_handle=second, cells=[CellEdit(column="at", value=None)]),
            ],
        )
    )
    script, params = google.scripts[0]
    path = f"`{P}`.`{DS}`.`keyed`"
    assert script == (
        "BEGIN TRANSACTION;\n"
        f"UPDATE {path} SET `name` = @v0_0 WHERE `id` = @k0_0;\n"
        f"ASSERT @@row_count = 1 AS '{GONE}';\n"
        f"UPDATE {path} SET `at` = @v1_0 WHERE `id` = @k1_0;\n"
        f"ASSERT @@row_count = 1 AS '{GONE}';\n"
        "COMMIT TRANSACTION;"
    )
    assert params == {"v0_0": "b", "k0_0": "1", "v1_0": None, "k1_0": "2"}
    assert result.kind == "updated" and result.rows[0].values[1] == "b"
    assert json.loads(result.rows[0].row_handle)[1][1] == "b"


async def test_a_row_that_is_gone_undoes_the_batch_as_a_conflict() -> None:
    google = Google()
    source = adapter(google)
    first, _ = await _handles(source)
    google.fail = f"Query error: {GONE} at [3:1]"
    with pytest.raises(RowConflict):
        await source.update_cell(UpdateCellRequest(node_id=KEYED, row_handle=first, column="name", value="x"))
    with pytest.raises(RowConflict):
        await source.delete_rows(DeleteRowsRequest(node_id=KEYED, row_handles=[first]))


async def test_what_the_grid_may_not_change_is_refused_before_anything_runs() -> None:
    google = Google()
    source = adapter(google)
    first, _ = await _handles(source)
    with pytest.raises(ValueError, match="not edited in the grid"):
        await source.update_cell(UpdateCellRequest(node_id=KEYED, row_handle=first, column="id", value="9"))
    rejected = await source.update_cells(
        UpdateCellsRequest(node_id=KEYED, rows=[RowEdit(row_handle=first, cells=[CellEdit(column="at", value="soon")])])
    )
    assert isinstance(rejected, CellsRejected) and rejected.cells[0].column == "at"
    with pytest.raises(ValueError, match="console"):
        await adapter(Google(), paid=False).update_cell(
            UpdateCellRequest(node_id=KEYED, row_handle=first, column="name", value="x")
        )
    assert google.scripts == []


async def test_a_costly_change_is_sent_to_the_console() -> None:
    google = Google(dry_bytes=str(2 * 1024**3))
    source = adapter(google)
    first, _ = await _handles(source)
    with pytest.raises(ValueError, match="make it in the console"):
        await source.update_cell(UpdateCellRequest(node_id=KEYED, row_handle=first, column="name", value="x"))
    assert google.scripts == []


async def test_rows_are_deleted_together_and_counted() -> None:
    google = Google()
    source = adapter(google)
    first, second = await _handles(source)
    result = await source.delete_rows(DeleteRowsRequest(node_id=KEYED, row_handles=[first, second]))
    assert result.deleted == 2
    script, _ = google.scripts[0]
    assert "DELETE FROM" in script and "WHERE (`id` = @k0_0) OR (`id` = @k1_0)" in script
    assert f"ASSERT @@row_count = 2 AS '{GONE}'" in script


async def test_a_row_inserted_in_the_grid_is_named_by_its_key() -> None:
    google = Google()
    inserted = await adapter(google).insert_row(
        InsertRowRequest(node_id=KEYED, values=[InsertValue(column="id", value="3"), InsertValue(column="name", value="c")])
    )
    assert google.loads == 1
    assert json.loads(inserted.row_handle or "") == [["3"], ["3", "c", None, None]]
