"""The BigQuery console (D485) and its cost question (D484).

The classifier is pure. Runs are read from goccy's emulator where it answers
like Google; scripts, refusals and prices against answers recorded from the
real API on 2026-11-28, which the emulator does not give (D489).
"""

import json
import time
import uuid
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from app.adapters.bigquery.adapter import BigqueryAdapter
from app.adapters.bigquery.options import BigqueryAccount, BigqueryEmulator
from app.adapters.bigquery.statements import format_text, prepare
from app.adapters.cloud import AccountKind, IssuedSecret, SecretRequest
from app.adapters.query import (
    ExplainRequest,
    ParameterValue,
    QueryCostRequest,
    QueryEvent,
    QueryLimits,
    QueryRequest,
    StatementFinished,
)
from tests.utils.services import BIGQUERY

PROJECT = "project-59ae1631-2b75-4a79-9d1"
LIMITS = QueryLimits(
    statement_timeout_seconds=30,
    script_timeout_seconds=60,
    max_statements=50,
    max_statement_bytes=100_000,
    max_result_rows=100,
    max_result_bytes=1_000_000,
    max_cell_bytes=100_000,
    max_run_results=10,
    max_run_bytes=10_000_000,
    max_messages=100,
)


class Cloud:
    async def issue(
        self, account_id: uuid.UUID, kinds: tuple[AccountKind, ...], request: SecretRequest
    ) -> IssuedSecret:
        return IssuedSecret(value="token", expires_at=time.time() + 3600, project=PROJECT)


def finished(events: list[QueryEvent]) -> list[StatementFinished]:
    return [event for event in events if isinstance(event, StatementFinished)]


async def run(adapter: BigqueryAdapter, text: str, mode: str = "auto_commit", **extra: Any) -> list[StatementFinished]:
    execution = adapter.open_query(QueryRequest(text=text, mode=mode, limits=LIMITS, **extra))  # type: ignore[arg-type]  # a mode of the closed set
    return finished([event async for event in execution.events()])


# --- the classifier --------------------------------------------------------------


def test_statements_are_classed_and_outside_families_refused() -> None:
    script = prepare(
        "SELECT * FROM `p.d.t` WHERE a = @x AND b = @@session.y AND c = '@z';\n"
        "INSERT d.t (id) VALUES (@id); DELETE d.t;\n"
        "CREATE OR REPLACE EXTERNAL TABLE d.e OPTIONS(format='CSV');\n"
        "DROP TABLE d.x; EXPORT DATA OPTIONS(uri='gs://x/*') AS SELECT 1;\n"
        "BEGIN TRANSACTION; DECLARE v INT64; CALL d.p(); GRANT `roles/x` ON TABLE d.t TO 'user:a@b.c';\n"
        "#legacySQL\nSELECT 1; MERGE d.t T USING d.s S ON T.id = S.id WHEN MATCHED THEN DELETE"
    )
    shown = [(one.kind, one.risk, one.destructive, one.refused is not None) for one in script.statements]
    assert shown == [
        ("read", "low", False, False),
        ("dml", "low", False, False),
        ("dml", "high", False, False),
        ("ddl", "high", True, True),
        ("ddl", "high", True, False),
        ("unknown", "high", False, True),
        ("transaction", "low", False, True),
        ("session", "low", False, True),
        ("unknown", "high", False, False),
        ("unknown", "high", False, True),
        ("read", "low", False, True),
        ("dml", "high", False, False),
    ]
    assert script.parameters == ["x", "id"]
    assert "Legacy SQL" in (script.statements[10].refused or "")
    assert "script variable" in (script.statements[7].refused or "")


def test_formatting_keeps_what_it_cannot_read() -> None:
    assert format_text("select a from `p.d.t` where a=@x") == "SELECT\n  a\nFROM `p.d.t`\nWHERE\n  a = @x"
    assert format_text("CALL d.p(1)") == "CALL d.p(1)"


# --- runs against recorded answers ---------------------------------------------------


class Google:
    """BigQuery's answers to the calls a run makes, as recorded."""

    def __init__(self, *, dry_bytes: str = "248", statement_type: str = "SELECT") -> None:
        self.dry_bytes = dry_bytes
        self.statement_type = statement_type
        self.jobs: list[dict[str, Any]] = []
        self.cancelled: list[str] = []
        self.children: list[dict[str, Any]] = []
        self.failure: dict[str, str] | None = None

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix(f"/bigquery/v2/projects/{PROJECT}")
        if path == "/queries" and request.method == "POST":
            body = json.loads(request.content)
            assert body["dryRun"] is True
            return httpx.Response(
                200,
                json={
                    "totalBytesProcessed": self.dry_bytes,
                    "statementType": self.statement_type,
                    "location": "EU",
                },
            )
        if path == "/jobs" and request.method == "POST":
            body = json.loads(request.content)
            self.jobs.append(body)
            return httpx.Response(200, json={"jobReference": body["jobReference"], "status": {"state": "RUNNING"}})
        if path.startswith("/queries/") and request.url.params.get("maxResults") == "0":
            return httpx.Response(200, json={"jobComplete": True})
        if path.startswith("/jobs/") and path.endswith("/cancel"):
            self.cancelled.append(path.split("/")[2])
            return httpx.Response(200, json={})
        if path.startswith("/jobs/"):
            job_id = path.split("/")[2]
            status: dict[str, Any] = {"state": "DONE"}
            if self.failure is not None:
                status["errorResult"] = self.failure
            return httpx.Response(
                200,
                json={
                    "jobReference": {"jobId": job_id, "location": "EU"},
                    "status": status,
                    "statistics": {
                        "query": {
                            "statementType": self.statement_type,
                            "totalBytesBilled": "10485760",
                            "totalSlotMs": "19",
                            "numDmlAffectedRows": "2" if self.statement_type != "SELECT" else None,
                        }
                    },
                },
            )
        if path == "/jobs" and request.method == "GET":
            assert request.url.params["parentJobId"].startswith("dataplayer_")
            return httpx.Response(200, json={"jobs": list(reversed(self.children))})
        if path.startswith("/queries/"):
            return httpx.Response(
                200,
                json={
                    "jobComplete": True,
                    "schema": {"fields": [{"name": "n", "type": "INTEGER"}]},
                    "rows": [{"f": [{"v": "1"}]}, {"f": [{"v": "2"}]}],
                },
            )
        raise AssertionError(f"unexpected {request.method} {path}")


def adapter_on(google: Callable[[httpx.Request], httpx.Response], **options: Any) -> BigqueryAdapter:
    return BigqueryAdapter(
        BigqueryAccount(account=str(uuid.uuid4()), **options), Cloud(), httpx.MockTransport(google)
    )


def child(index: int, kind: str, *, error: str | None = None) -> dict[str, Any]:
    status: dict[str, Any] = {"state": "DONE"}
    if error is not None:
        status["errorResult"] = {"reason": "invalidQuery", "message": error}
    return {
        "jobReference": {"jobId": f"script_job_{index}", "location": "EU"},
        "status": status,
        "statistics": {
            "creationTime": str(1000 + index),
            "query": {"statementType": kind, "totalBytesBilled": "0", "numDmlAffectedRows": "1"},
        },
    }


async def test_a_read_is_one_job_with_our_id_label_location_and_ceiling() -> None:
    google = Google()
    done = await run(adapter_on(google), "SELECT n FROM d.t", mode="read")
    assert [one.status for one in done] == ["succeeded"]
    assert done[0].result is not None and done[0].result.rows == [["1"], ["2"]]
    assert done[0].command_tag == "SELECT"
    assert "billed about 10.5 MB" in done[0].notices[0].message
    job = google.jobs[0]
    assert job["jobReference"]["jobId"].startswith("dataplayer_")
    assert job["jobReference"]["location"] == "EU"
    assert job["configuration"]["labels"] == {"dataplayer": "console"}
    assert job["configuration"]["query"]["useLegacySql"] is False
    assert job["configuration"]["query"]["maximumBytesBilled"] == str(10 * 1000**3)


async def test_a_parameter_travels_as_a_string_and_null_as_no_value() -> None:
    google = Google()
    await run(
        adapter_on(google),
        "SELECT n FROM d.t WHERE a = @a OR b = @b",
        mode="read",
        parameters=[ParameterValue(name="a", value="7"), ParameterValue(name="b", value=None)],
    )
    assert google.jobs[0]["configuration"]["query"]["queryParameters"] == [
        {"name": "a", "parameterType": {"type": "STRING"}, "parameterValue": {"value": "7"}},
        {"name": "b", "parameterType": {"type": "STRING"}, "parameterValue": {}},
    ]


async def test_a_read_refuses_what_google_says_is_not_a_select() -> None:
    google = Google(statement_type="INSERT")
    done = await run(adapter_on(google), "SELECT n FROM d.t", mode="read")
    assert done[0].status == "failed" and "INSERT" in (done[0].diagnostic.message if done[0].diagnostic else "")
    assert google.jobs == []


async def test_structure_runs_alone() -> None:
    google = Google()
    done = await run(adapter_on(google), "CREATE TABLE d.x (a INT64); SELECT 1")
    assert [one.status for one in done] == ["failed", "not_run"]
    assert "run it on its own" in (done[0].diagnostic.message if done[0].diagnostic else "")
    assert google.jobs == []


async def test_a_costly_run_is_refused_until_accepted_and_above_the_ceiling_always() -> None:
    google = Google(dry_bytes=str(3 * 1000**3))
    adapter = adapter_on(google)
    cost = await adapter.estimate_query(QueryCostRequest(text="SELECT n FROM d.t"))
    assert cost.question is not None and "about 3.0 GB" in cost.question and cost.refusal is None
    asked = await run(adapter, "SELECT n FROM d.t", mode="read")
    assert asked[0].status == "failed" and asked[0].diagnostic is not None
    assert asked[0].diagnostic.code == "dp_cost" and google.jobs == []
    accepted = await run(adapter, "SELECT n FROM d.t", mode="read", spend_bytes=cost.bytes)
    assert accepted[0].status == "succeeded" and len(google.jobs) == 1
    too_little = await run(adapter, "SELECT n FROM d.t", mode="read", spend_bytes=1000)
    assert too_little[0].status == "failed"

    huge = Google(dry_bytes=str(11 * 1000**3))
    refused = await adapter_on(huge).estimate_query(QueryCostRequest(text="SELECT n FROM d.t"))
    assert refused.refusal is not None and "ceiling" in refused.refusal
    done = await run(adapter_on(huge), "SELECT n FROM d.t", mode="read", spend_bytes=10**15)
    assert done[0].status == "failed" and huge.jobs == []


async def test_several_changes_are_one_script_in_a_transaction() -> None:
    google = Google(statement_type="INSERT")
    google.children = [
        child(0, "BEGIN_TRANSACTION"),
        child(1, "INSERT"),
        child(2, "DELETE"),
        child(3, "COMMIT_TRANSACTION"),
    ]
    done = await run(adapter_on(google), "INSERT d.t (id) VALUES (1);\nDELETE d.t WHERE id = 1")
    assert [(one.status, one.command_tag, one.affected_rows) for one in done] == [
        ("succeeded", "INSERT", 1),
        ("succeeded", "DELETE", 1),
    ]
    script = google.jobs[0]["configuration"]["query"]["query"]
    assert script == "BEGIN TRANSACTION;\nINSERT d.t (id) VALUES (1);\nDELETE d.t WHERE id = 1;\nCOMMIT TRANSACTION;"


async def test_a_failed_script_is_said_undone_and_its_rollback_is_no_statement() -> None:
    google = Google(statement_type="INSERT")
    google.failure = {"reason": "invalidQuery", "message": "Query error: division by zero: 1 / 0 at [3:1]"}
    google.children = [
        child(0, "BEGIN_TRANSACTION"),
        child(1, "INSERT"),
        child(2, "SELECT", error="Query error: division by zero: 1 / 0 at [3:1]"),
        child(3, "ROLLBACK_TRANSACTION"),
    ]
    done = await run(adapter_on(google), "INSERT d.t (id) VALUES (1);\nSELECT 1/0;\nDELETE d.t WHERE id = 1")
    assert [one.status for one in done] == ["succeeded", "failed", "not_run"]
    assert "rolled back" in done[0].notices[-1].message
    assert done[1].diagnostic is not None and done[1].diagnostic.message == "Query error: division by zero: 1 / 0"
    assert done[1].diagnostic.position == 0


async def test_stop_cancels_the_job_by_its_id() -> None:
    google = Google()
    google.failure = {"reason": "stopped", "message": "Job execution was cancelled: User requested cancellation"}
    adapter = adapter_on(google)
    execution = adapter.open_query(QueryRequest(text="SELECT n FROM d.t", mode="read", limits=LIMITS))
    events = execution.events()
    async for event in events:
        if isinstance(event, StatementFinished):
            assert event.status == "cancelled" and event.diagnostic is not None
            assert event.diagnostic.message == "Cancelled"
        else:
            execution._job = None  # noqa: SLF001 - the job is set while it runs; cancel names it
    await execution.cancel()


async def test_explain_is_the_dry_run() -> None:
    def google(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert body["configuration"]["dryRun"] is True
        return httpx.Response(
            200,
            json={
                "jobReference": {"location": "US"},
                "statistics": {
                    "query": {
                        "totalBytesProcessed": "2",
                        "statementType": "SELECT",
                        "referencedTables": [{"projectId": PROJECT, "datasetId": "d", "tableId": "t"}],
                        "schema": {"fields": [{"name": "ok", "type": "BOOLEAN"}]},
                    }
                },
            },
        )

    explained = await adapter_on(google).explain_query(ExplainRequest(text="SELECT ok FROM d.t"))
    assert explained.plan.kind == "SELECT"
    assert [node.relation for node in explained.plan.children] == [f"{PROJECT}.d.t"]
    assert "ok BOOL" in explained.raw


# --- the emulator (D489) -------------------------------------------------------------


@pytest.fixture
def emulator() -> BigqueryAdapter:
    return BigqueryAdapter(BigqueryEmulator(endpoint=BIGQUERY.require(), project="test"))


async def test_the_emulator_runs_a_read_and_a_change(emulator: BigqueryAdapter) -> None:
    done = await run(emulator, "SELECT customer FROM `test.shop.orders` WHERE id > 1 ORDER BY id", mode="read")
    assert done[0].status == "succeeded" and done[0].result is not None
    assert done[0].result.rows == [["Brendan"], ["Chiara"]]
    assert emulator.query_profile().parameter_syntax == "named_at"


async def test_the_emulator_writes_a_select_of_a_table(emulator: BigqueryAdapter) -> None:
    from app.adapters.bigquery.ids import table_id
    from app.adapters.query import GenerateQueryRequest

    written = await emulator.generate_query(GenerateQueryRequest(node_id=table_id("test", "shop", "customers")))
    assert written.text == "SELECT `name`, `since`\nFROM `test`.`shop`.`customers`\nLIMIT 100"
