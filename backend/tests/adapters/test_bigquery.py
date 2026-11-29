"""The BigQuery source, read only (D480–D484).

Google's answers are stubbed with what the real API gave on 2026-11-28 (the
cost guard and the refusals cannot be seen on the emulator, whose dry run
reads nothing); the catalog, the relation and the free and queried pages are
read again from goccy's emulator (D489).
"""

import json
import time
import uuid
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from app.adapters.bigquery.adapter import BigqueryAdapter
from app.adapters.bigquery.cost import billed, judge
from app.adapters.bigquery.ids import dataset_id, named, project_id, table_id
from app.adapters.bigquery.options import BigqueryAccount, BigqueryEmulator
from app.adapters.bigquery.relation import TableFacts, ddl_of
from app.adapters.bigquery.session import BigquerySession
from app.adapters.bigquery.types import cells, column_facts, column_type, parameter_of
from app.adapters.cloud import AccountKind, IssuedSecret, SecretRequest
from app.adapters.fetch import FetchRequest, NullFilter, ScalarFilter, Sort
from app.adapters.protocol import AdapterError, NodeNotFound
from tests.utils.services import BIGQUERY

ACCOUNT = str(uuid.uuid4())
PROJECT = "project-59ae1631-2b75-4a79-9d1"

# `tables.get` of the probe's table, as Google answered it.
SCHEMA = [
    {"name": "id", "type": "INTEGER"},
    {"name": "n", "type": "NUMERIC"},
    {"name": "f", "type": "FLOAT"},
    {"name": "ok", "type": "BOOLEAN"},
    {"name": "s", "type": "STRING"},
    {"name": "bt", "type": "BYTES"},
    {"name": "d", "type": "DATE"},
    {"name": "dt", "type": "DATETIME"},
    {"name": "ts", "type": "TIMESTAMP"},
    {"name": "iv", "type": "INTERVAL"},
    {"name": "r", "type": "RANGE", "rangeElementType": {"type": "DATE"}},
    {"name": "g", "type": "GEOGRAPHY"},
    {"name": "j", "type": "JSON"},
    {
        "name": "st",
        "type": "RECORD",
        "fields": [{"name": "a", "type": "INTEGER"}, {"name": "b", "type": "STRING", "mode": "REPEATED"}],
    },
    {"name": "arr", "type": "INTEGER", "mode": "REPEATED"},
]
ROW = {
    "f": [
        {"v": "9223372036854775807"},
        {"v": "123.456789"},
        {"v": "NaN"},
        {"v": "true"},
        {"v": "hi"},
        {"v": "AP8="},
        {"v": "2026-11-28"},
        {"v": "2026-11-28T10:11:12.123456"},
        {"v": "1795860672123456"},
        {"v": "0-0 3 0:0:0"},
        {"v": "[2026-01-01, 2026-02-01)"},
        {"v": "POINT(1 2)"},
        {"v": '{"x":[1,2]}'},
        {"v": {"f": [{"v": "1"}, {"v": [{"v": "a"}, {"v": "b"}]}]}},
        {"v": [{"v": "1"}, {"v": "2"}, {"v": "3"}]},
    ]
}
TABLE = {
    "tableReference": {"projectId": PROJECT, "datasetId": "dataplayer_test", "tableId": "t"},
    "type": "TABLE",
    "location": "US",
    "numRows": "2",
    "numBytes": "248",
    "creationTime": "1795878956834",
    "lastModifiedTime": "1795878958418",
    "schema": {"fields": SCHEMA},
}


class Cloud:
    """An account that issues a token, and counts how often it was asked."""

    def __init__(self, life: float = 3600.0, project: str | None = PROJECT) -> None:
        self.asked = 0
        self._life = life
        self._project = project

    async def issue(
        self, account_id: uuid.UUID, kinds: tuple[AccountKind, ...], request: SecretRequest
    ) -> IssuedSecret:
        self.asked += 1
        return IssuedSecret(
            value=f"token-{self.asked}", expires_at=time.time() + self._life, project=self._project
        )


def google(handler: Callable[[httpx.Request], httpx.Response]) -> httpx.MockTransport:
    return httpx.MockTransport(handler)


def account(**changes: Any) -> BigqueryAccount:
    return BigqueryAccount(account=ACCOUNT, **changes)


def refused(status: int, reason: str, message: str = "") -> httpx.Response:
    return httpx.Response(
        status, json={"error": {"code": status, "message": message, "errors": [{"reason": reason, "message": message}]}}
    )


# --- ids, options, types -------------------------------------------------------


def test_an_id_names_a_project_with_a_dot_and_a_colon() -> None:
    project = "example.com:shop-data"
    assert named(project_id(project)).project == project
    assert named(dataset_id(project, "sales")) == named(f"{project_id(project)}.sales")
    found = named(table_id(project, "sales", "orders 2026"))
    assert (found.project, found.dataset, found.table) == (project, "sales", "orders 2026")


def test_options_refuse_a_project_that_is_not_one() -> None:
    with pytest.raises(ValueError, match="not a Google Cloud project id"):
        account(more_projects="bigquery-public-data\nNot A Project")
    assert account(more_projects=" bigquery-public-data \n\nbigquery-public-data").more_projects == (
        "bigquery-public-data"
    )


def test_every_type_crosses_as_text_the_grid_knows() -> None:
    shown = cells(SCHEMA, ROW)
    assert shown[0] == "9223372036854775807"  # 64-bit exact
    assert shown[2] == "NaN"
    assert shown[5] == "AP8="
    assert shown[8] == "2026-11-28T10:11:12.123456Z"
    assert shown[13] == '{"a":1,"b":["a","b"]}'
    assert shown[14] == "[1,2,3]"
    assert json.loads(shown[12] or "") == {"x": [1, 2]}
    assert cells(SCHEMA[:1], {"f": [{"v": None}]}) == [None]


def test_types_are_written_in_googlesql_and_say_what_the_grid_may_do() -> None:
    assert column_type(SCHEMA[13]).sql == "STRUCT<`a` INT64, `b` ARRAY<STRING>>"
    assert column_type(SCHEMA[14]).sql == "ARRAY<INT64>"
    assert column_type(SCHEMA[12]).category == "json"
    assert column_facts(SCHEMA[13]) == column_facts(SCHEMA[14])
    assert column_facts(SCHEMA[14]).operators == [] and not column_facts(SCHEMA[14]).sortable
    assert not column_facts(SCHEMA[11]).sortable
    assert "contains" in column_facts(SCHEMA[4]).operators
    assert column_facts(SCHEMA[3]).operators == ["eq", "ne", "is_null", "is_not_null"]


def test_a_filter_value_is_a_typed_parameter_or_refused() -> None:
    assert parameter_of(SCHEMA[0], "42") == ("INT64", "42")
    assert parameter_of(SCHEMA[8], "2026-11-28T10:00:00+02:00") == ("TIMESTAMP", "2026-11-28 08:00:00.000000+00:00")
    assert parameter_of(SCHEMA[8], "2026-11-28 10:00") == ("TIMESTAMP", "2026-11-28 10:00:00.000000+00:00")
    for field, value in ((SCHEMA[0], "1.5"), (SCHEMA[0], "NaN"), (SCHEMA[3], "yes"), (SCHEMA[6], "tomorrow")):
        with pytest.raises(ValueError):
            parameter_of(field, value)
    with pytest.raises(ValueError):
        parameter_of(SCHEMA[11], "POINT(1 2)")


def test_the_ddl_is_generated_from_what_google_says() -> None:
    body = {
        **TABLE,
        "timePartitioning": {"type": "DAY", "field": "ts"},
        "requirePartitionFilter": True,
        "clustering": {"fields": ["s"]},
        "description": 'Orders "live"',
    }
    ddl = ddl_of(TableFacts(PROJECT, "dataplayer_test", "t", body))
    assert ddl.startswith(f"CREATE TABLE `{PROJECT}`.`dataplayer_test`.`t`\n(\n  `id` INT64,")
    assert "PARTITION BY TIMESTAMP_TRUNC(`ts`, DAY)" in ddl
    assert "CLUSTER BY `s`" in ddl
    assert 'description="Orders \\"live\\""' in ddl and "require_partition_filter=TRUE" in ddl
    view = ddl_of(TableFacts(PROJECT, "d", "v", {"type": "VIEW", "view": {"query": "SELECT 1"}}))
    assert view == f"CREATE VIEW `{PROJECT}`.`d`.`v`\nAS SELECT 1;"


# --- the cost guard ------------------------------------------------------------


def test_google_bills_at_least_ten_mib_a_table_and_rounds_up() -> None:
    assert billed(0, 1) == 0
    assert billed(240, 1) == 10 * 1024**2
    assert billed(240, 2) == 20 * 1024**2
    assert billed(30 * 1024**2 + 1, 1) == 31 * 1024**2


def test_the_guard_refuses_above_the_ceiling_and_asks_above_the_threshold() -> None:
    options = account(ceiling_bytes=10 * 1000**3, question_bytes=1000**3)
    with pytest.raises(AdapterError, match="above this connection's ceiling of 10.0 GB"):
        judge(options, 11 * 1000**3, accepted=None)
    asked = judge(options, 3_200_000_000, accepted=None)
    assert asked.question == "This page is a query that would read about 3.2 GB, ≈ 0.02 USD at 6.25 USD per TiB."
    assert judge(options, 3_200_000_000, accepted=3_200_000_000).question is None
    assert judge(options, 3_200_000_000, accepted=1_000).question is not None
    assert judge(options, 500_000_000, accepted=None).question is None
    free = judge(account(price_per_tib=0), 3_200_000_000, accepted=None)
    assert free.question == "This page is a query that would read about 3.2 GB."
    # The emulator spends nothing, and is asked nothing.
    assert judge(BigqueryEmulator(project="test"), 10**15, accepted=None).question is None


# --- the session, against Google's recorded answers -----------------------------


async def test_a_refusal_is_said_by_what_it_means() -> None:
    answers = {
        "/bigquery/v2/projects": refused(403, "accessDenied", "User does not have bigquery.jobs.create"),
    }
    session = BigquerySession(account(), Cloud(), google(lambda request: answers[request.url.path]))
    result = await session.check()
    assert not result.ok and result.error_kind == "auth"
    assert "Job User to query" in result.message and "bigquery.jobs" not in result.message

    def invalid(_request: httpx.Request) -> httpx.Response:
        return refused(400, "invalidQuery", "Syntax error: Unexpected identifier " + "x" * 600)

    session = BigquerySession(account(), Cloud(), google(invalid))
    with pytest.raises(AdapterError) as failure:
        await session.estimate("SELEC 1", {})
    assert failure.value.message.startswith("Syntax error") and len(failure.value.message) == 500

    def over(_request: httpx.Request) -> httpx.Response:
        return refused(400, "bytesBilledLimitExceeded", "Query exceeded limit for bytes billed: 1.")

    session = BigquerySession(account(), Cloud(), google(over))
    with pytest.raises(AdapterError, match="cost ceiling"):
        await session.query("SELECT 1", {}, rows=1)


async def test_the_billing_project_is_the_keys_own_when_none_is_written() -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        assert request.headers["Authorization"] == "Bearer token-1"
        return httpx.Response(200, json={"totalBytesProcessed": "0", "statementType": "SELECT"})

    session = BigquerySession(account(), Cloud(), google(handler))
    await session.estimate("SELECT 1", {})
    assert seen == [f"/bigquery/v2/projects/{PROJECT}/queries"]
    session = BigquerySession(account(), Cloud(project=None), google(handler))
    with pytest.raises(AdapterError, match="write the billing project"):
        await session.estimate("SELECT 1", {})


async def test_a_token_near_its_end_is_asked_for_again() -> None:
    cloud = Cloud(life=60.0)
    tokens: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        tokens.append(request.headers["Authorization"])
        return httpx.Response(200, json={"projects": []})

    session = BigquerySession(account(), cloud, google(handler))
    await session.call("GET", "/projects")
    await session.call("GET", "/projects")
    assert tokens == ["Bearer token-1", "Bearer token-2"]
    lasting = BigquerySession(account(), Cloud(), google(handler))
    await lasting.call("GET", "/projects")
    await lasting.call("GET", "/projects")
    assert tokens[-2:] == ["Bearer token-1", "Bearer token-1"]


def _adapter(handler: Callable[[httpx.Request], httpx.Response], **options: Any) -> BigqueryAdapter:
    return BigqueryAdapter(account(**options), Cloud(), google(handler))


def _routes(*, dry_bytes: str = "1332943", billed_bytes: str = "10485760", cache: bool = False) -> tuple[
    Callable[[httpx.Request], httpx.Response], list[dict[str, Any]]
]:
    jobs: list[dict[str, Any]] = []
    prefix = f"/bigquery/v2/projects/{PROJECT}"

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == f"{prefix}/datasets/dataplayer_test/tables/t":
            return httpx.Response(200, json=TABLE)
        if path == f"{prefix}/datasets/dataplayer_test/tables/t/data":
            assert request.url.params["startIndex"] == "1"
            assert request.url.params["maxResults"] == "2"
            return httpx.Response(200, json={"totalRows": "2", "rows": [ROW]})
        if path == f"{prefix}/queries" and request.method == "POST":
            body = json.loads(request.content)
            jobs.append(body)
            if body.get("dryRun"):
                return httpx.Response(200, json={"totalBytesProcessed": dry_bytes, "statementType": "SELECT"})
            return httpx.Response(
                200,
                json={
                    "jobComplete": True,
                    "jobReference": {"jobId": "job_1", "location": "US"},
                    "schema": {"fields": SCHEMA},
                    "rows": [ROW],
                    "totalBytesBilled": billed_bytes,
                    "cacheHit": cache,
                },
            )
        return refused(404, "notFound", "Not found")

    return handler, jobs


NODE = table_id(PROJECT, "dataplayer_test", "t")


async def test_an_unfiltered_page_is_read_without_a_query() -> None:
    handler, jobs = _routes()
    page = await _adapter(handler).fetch(FetchRequest(node_id=NODE, limit=1, offset=1))
    assert page.rows[0][0] == "9223372036854775807"
    assert jobs == [] and page.cost is None
    assert not page.update_supported and "console" in (page.update_reason or "")
    assert "query" in page.page_commands


async def test_a_filtered_page_is_a_parameterised_query_carrying_the_ceiling() -> None:
    handler, jobs = _routes()
    page = await _adapter(handler).fetch(
        FetchRequest(
            node_id=NODE,
            limit=10,
            filters=[ScalarFilter(column="s", op="contains", value="h'i"), NullFilter(column="d", op="is_not_null")],
            sort=[Sort(column="ts", descending=True)],
        )
    )
    dry, run = jobs
    assert dry["dryRun"] is True and "maximumBytesBilled" not in dry
    expected = (
        "SELECT `id`, `n`, `f`, `ok`, `s`, `bt`, `d`, `dt`, `ts`, `iv`, `r`, `g`, `j`, `st`, `arr` "
        "FROM `PROJECT`.`dataplayer_test`.`t` WHERE STRPOS(`s`, @p0) > 0 AND `d` IS NOT NULL "
        "ORDER BY `ts` DESC LIMIT 11 OFFSET 0"
    )
    assert run["query"] == expected.replace("PROJECT", PROJECT)
    assert run["queryParameters"] == [
        {"name": "p0", "parameterType": {"type": "STRING"}, "parameterValue": {"value": "h'i"}}
    ]
    assert run["maximumBytesBilled"] == str(10 * 1000**3) and run["useLegacySql"] is False
    assert run["location"] == "US" and run["labels"] == {"dataplayer": "grid"}
    assert page.cost is not None and page.cost.question is None
    assert page.cost.note == "Read by a query that billed about 10.5 MB, < 0.01 USD at 6.25 USD per TiB"


async def test_a_costly_page_is_asked_about_then_read_once_accepted() -> None:
    handler, jobs = _routes(dry_bytes=str(3 * 1000**3))
    adapter = _adapter(handler)
    request = FetchRequest(node_id=NODE, filters=[ScalarFilter(column="id", op="gt", value="1")])
    asked = await adapter.fetch(request)
    assert asked.rows == [] and asked.cost is not None and asked.cost.question is not None
    assert "about 3.0 GB" in asked.cost.question
    assert [job.get("dryRun") for job in jobs] == [True]
    read = await adapter.fetch(request.model_copy(update={"spend_bytes": asked.cost.bytes}))
    assert len(read.rows) == 1 and [job.get("dryRun") for job in jobs] == [True, True, None]


async def test_a_page_above_the_ceiling_is_refused_without_running() -> None:
    handler, jobs = _routes(dry_bytes=str(11 * 1000**3))
    with pytest.raises(AdapterError, match="above this connection's ceiling"):
        await _adapter(handler).fetch(
            FetchRequest(node_id=NODE, sort=[Sort(column="id")], spend_bytes=10**15)
        )
    assert len(jobs) == 1


async def test_a_table_needing_a_partition_filter_says_which_column() -> None:
    body = {**TABLE, "timePartitioning": {"type": "DAY", "field": "d"}, "requirePartitionFilter": True}

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=body)

    with pytest.raises(AdapterError, match='filter on "d"'):
        await _adapter(handler).fetch(FetchRequest(node_id=NODE, sort=[Sort(column="id")]))


async def test_a_filter_is_refused_before_google_is_asked() -> None:
    handler, jobs = _routes()
    adapter = _adapter(handler)
    with pytest.raises(ValueError, match="Invalid value"):
        await adapter.fetch(FetchRequest(node_id=NODE, filters=[ScalarFilter(column="id", op="eq", value="x")]))
    with pytest.raises(ValueError, match="Cannot sort"):
        await adapter.fetch(FetchRequest(node_id=NODE, sort=[Sort(column="st")]))
    with pytest.raises(ValueError, match="no column"):
        await adapter.fetch(FetchRequest(node_id=NODE, sort=[Sort(column="nope")]))
    assert jobs == []


async def test_a_gone_table_is_a_missing_node() -> None:
    handler, _ = _routes()
    with pytest.raises(NodeNotFound):
        await _adapter(handler).relation_model(table_id(PROJECT, "dataplayer_test", "gone"))


async def test_a_project_the_account_may_not_list_says_so() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return refused(403, "accessDenied", "Access Denied")

    adapter = _adapter(handler, more_projects="someone-elses")
    roots = await adapter.list_children(None)
    assert [node.name for node in roots] == ["System", PROJECT, "someone-elses"]
    with pytest.raises(AdapterError, match='datasets of "someone-elses"'):
        await adapter.list_children(roots[2].id)


# --- the emulator (D489) ---------------------------------------------------------


@pytest.fixture
def emulator() -> BigqueryAdapter:
    return BigqueryAdapter(BigqueryEmulator(endpoint=BIGQUERY.require(), project="test"))


async def test_the_emulator_is_checked_and_browsed(emulator: BigqueryAdapter) -> None:
    assert (await emulator.check_connection()).ok
    assert [node.name for node in await emulator.list_children(None)] == ["System", "test"]
    datasets = await emulator.list_children(project_id("test"))
    # The emulator keeps every job's result in a dataset of its own (D489).
    assert {(node.name, node.kind) for node in datasets} >= {("empty", "schema"), ("shop", "schema")}
    tables = await emulator.list_children(dataset_id("test", "shop"))
    assert [node.name for node in tables] == ["customers", "orders"]
    path = await emulator.path_to(table_id("test", "shop", "orders"))
    assert [node.name for node in path] == ["test", "shop", "orders"]
    with pytest.raises(NodeNotFound):
        await emulator.path_to(table_id("test", "shop", "nope"))


async def test_the_emulator_describes_and_reads_a_table(emulator: BigqueryAdapter) -> None:
    orders = table_id("test", "shop", "orders")
    model = await emulator.relation_model(orders)
    assert [column.name for column in model.columns][:3] == ["id", "customer", "amount"]
    assert model.row_estimate == 3 and model.schema_name == "shop"
    summary = await emulator.node_summary(orders)
    assert summary.contents is not None
    free = await emulator.fetch(FetchRequest(node_id=orders, limit=3))
    assert [row[1] for row in free.rows] == ["Ada", "Brendan", "Chiara"]
    assert free.rows[0][6] == "2026-11-01T10:00:00Z"
    assert free.rows[0][8] == '{"city":"London","zip":"N1"}'
    queried = await emulator.fetch(
        FetchRequest(
            node_id=orders,
            filters=[ScalarFilter(column="customer", op="starts_with", value="B")],
            sort=[Sort(column="id", descending=True)],
        )
    )
    assert [row[1] for row in queried.rows] == ["Brendan"]
    assert queried.cost is not None and queried.cost.question is None
