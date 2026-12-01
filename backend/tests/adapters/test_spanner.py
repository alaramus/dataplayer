"""The Spanner source, read only (D527–D529).

Spanner's answers that the emulator cannot give — a token, a refusal of the
real service — are stubbed with what Spanner said on 2026-12-01; the catalog,
the relations and the pages are read from the emulator, in both dialects.
"""

import time
import uuid
from collections.abc import Callable

import httpx
import pytest
from pydantic import ValidationError

from app.adapters.cloud import AccountKind, IssuedSecret, SecretRequest
from app.adapters.content import ContentRequest
from app.adapters.export import ExportRequest
from app.adapters.fetch import FetchRequest, NullFilter, ScalarFilter, Sort
from app.adapters.protocol import AdapterError, NodeNotFound
from app.adapters.resources import Pooling, ResourceStore
from app.adapters.spanner.adapter import SpannerAdapter
from app.adapters.spanner.ids import database_id, named, schema_id, table_id
from app.adapters.spanner.options import SpannerAccount, SpannerEmulator
from app.adapters.spanner.relation import ddl_of
from app.adapters.spanner.session import Gone, SessionGone, SpannerSession, refusal
from app.adapters.spanner.sql import Dialect
from app.adapters.spanner.types import cell, column_facts, parse_type, value_of
from tests.adapters.spanner_stand import Stand, spanner_stand  # noqa: F401 - the fixture

ACCOUNT = str(uuid.uuid4())
PROJECT = "project-59ae1631-2b75-4a79-9d1"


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
        return IssuedSecret(value=f"token-{self.asked}", expires_at=time.time() + self._life, project=self._project)


def google(handler: Callable[[httpx.Request], httpx.Response]) -> httpx.MockTransport:
    return httpx.MockTransport(handler)


# --- ids, options, types -------------------------------------------------------


def test_an_id_names_each_level_and_the_default_schema_is_written() -> None:
    assert named(table_id("lab", "g", "", "Singers")).table == "Singers"
    assert named(table_id("lab", "g", "", "Singers")).schema == ""
    assert named(schema_id("lab", "g", "shop")) == named("lab.g.shop")
    assert named(database_id("lab", "pg")).database == "pg"
    with pytest.raises(ValueError):
        named("a.b.c.d.e")


def test_options_refuse_a_project_or_an_instance_that_is_not_one() -> None:
    with pytest.raises(ValidationError):
        SpannerAccount(account=ACCOUNT, project="Not A Project")
    with pytest.raises(ValidationError):
        SpannerAccount(account=ACCOUNT, instance="has.dot")
    assert SpannerAccount(account=ACCOUNT, instance=" dp-spanner ").instance == "dp-spanner"


def test_both_dialects_quote_and_place_values_their_own_way() -> None:
    google_sql, postgres = Dialect.of("GOOGLE_STANDARD_SQL"), Dialect.of("POSTGRESQL")
    assert google_sql.path("", "Singers") == "`Singers`"
    assert google_sql.path("shop", "It`ems") == "`shop`.`It\\`ems`"
    assert postgres.path("public", "singers") == '"singers"'
    assert postgres.path("shop", 'it"ems') == '"shop"."it""ems"'
    assert google_sql.placeholder(0) == ("@p0", "p0")
    assert postgres.placeholder(0) == ("$1", "p1")


def test_every_type_is_read_from_its_text_in_either_dialect() -> None:
    assert parse_type("STRING(1024)", postgres=False).length == 1024
    assert parse_type("ARRAY<STRING(64)>", postgres=False).element is not None
    assert parse_type("character varying[]", postgres=True).json == {
        "code": "ARRAY",
        "arrayElementType": {"code": "STRING"},
    }
    assert parse_type("numeric", postgres=True).json == {"code": "NUMERIC", "typeAnnotation": "PG_NUMERIC"}
    assert parse_type("jsonb", postgres=True).json == {"code": "JSON", "typeAnnotation": "PG_JSONB"}
    assert not parse_type("TOKENLIST", postgres=False).readable
    assert column_facts(parse_type("ARRAY<INT64>", postgres=False)).operators == ["is_null", "is_not_null"]
    assert "contains" in column_facts(parse_type("STRING(MAX)", postgres=False)).operators


def test_values_cross_as_spanner_wrote_them() -> None:
    # As Spanner answered on 2026-12-01.
    assert cell({"code": "INT64"}, "9223372036854775807") == "9223372036854775807"
    assert cell({"code": "FLOAT64"}, "NaN") == "NaN"
    assert cell({"code": "FLOAT64"}, 9007199254740992) == "9007199254740992"
    assert cell({"code": "FLOAT64"}, 4.5) == "4.5"
    assert cell({"code": "BYTES"}, "AQI=") == "0x0102"
    assert cell({"code": "BOOL"}, True) == "true"
    assert cell({"code": "JSON"}, '{"a": [1, 2]}') == '{"a":[1,2]}'
    assert cell({"code": "ARRAY", "arrayElementType": {"code": "INT64"}}, ["1", None]) == "[1,null]"
    assert (
        cell(
            {"code": "STRUCT", "structType": {"fields": [{"name": "a", "type": {"code": "STRING"}}]}},
            ["x"],
        )
        == '{"a":"x"}'
    )


def test_a_value_written_back_is_checked_against_its_type() -> None:
    int64 = parse_type("INT64", postgres=False)
    assert value_of(int64, "42") == "42"
    with pytest.raises(ValueError):
        value_of(int64, "4.2")
    with pytest.raises(ValueError):
        value_of(int64, str(2**63))
    assert value_of(parse_type("FLOAT64", postgres=False), "nan") == "NaN"
    assert value_of(parse_type("BYTES(MAX)", postgres=False), "0x0102") == "AQI="
    assert value_of(parse_type("TIMESTAMP", postgres=False), "2026-01-02T03:04:05.123456789Z") == (
        "2026-01-02T03:04:05.123456789Z"
    )
    assert value_of(parse_type("TIMESTAMP", postgres=False), "2026-01-02 03:04:05+02:00") == "2026-01-02T01:04:05Z"
    assert value_of(parse_type("ARRAY<INT64>", postgres=False), "[1, 2]") == ["1", "2"]
    with pytest.raises(ValueError):
        value_of(parse_type("DATE", postgres=False), "yesterday")


def test_the_ddl_is_the_tables_own_statements_and_its_indexes() -> None:
    from app.adapters.spanner.inspection import RelationRow, TableFacts

    facts = TableFacts("i", "d", Dialect("google"), RelationRow("", "Albums", "BASE TABLE", "Singers", "CASCADE"))
    statements = [
        "CREATE TABLE Singers (\n  SingerId INT64,\n) PRIMARY KEY(SingerId)",
        "CREATE TABLE Albums (\n  AlbumId INT64,\n) PRIMARY KEY(AlbumId)",
        "CREATE INDEX AlbumsByTitle ON Albums(Title)",
        "CREATE INDEX AlbumsOther ON AlbumsOther(Title)",
    ]
    text = ddl_of(statements, facts)
    assert "CREATE TABLE Albums" in text and "AlbumsByTitle" in text
    assert "Singers (" not in text and "AlbumsOther" not in text


# --- refusals and the token ----------------------------------------------------------


def test_a_refusal_is_said_by_what_it_means() -> None:
    # Spanner's own words, then the emulator's gRPC number for the same thing.
    assert isinstance(
        refusal(404, {"error": {"code": 404, "message": "Database not found: x", "status": "NOT_FOUND"}}), Gone
    )
    assert isinstance(refusal(404, {"code": 5, "message": "Session not found: x"}), SessionGone)
    parent = refusal(
        404, {"error": {"code": 404, "message": "Parent row for row [1,1] in table Albums is missing.", "status": "NOT_FOUND"}}
    )
    assert isinstance(parent, AdapterError) and "Parent row" in parent.message
    denied = refusal(403, {"error": {"code": 403, "message": "x", "status": "PERMISSION_DENIED"}})
    assert isinstance(denied, AdapterError) and denied.error_kind == "auth" and "Database Reader" in denied.message
    caret = refusal(
        400, {"error": {"code": 400, "message": "Table not found: nope [at 1:15]\\nSELECT", "status": "INVALID_ARGUMENT"}}
    )
    assert isinstance(caret, AdapterError) and caret.message == "Table not found: nope [at 1:15]\nSELECT"


async def test_the_project_is_the_keys_own_and_the_token_is_renewed() -> None:
    seen: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.url.path, request.headers["Authorization"]))
        return httpx.Response(200, json={"instances": []})

    cloud = Cloud(life=60.0)
    session = SpannerSession(SpannerAccount(account=ACCOUNT), cloud, transport=google(handler))
    await session.instances()
    await session.instances()
    # A token near its end is asked for again before each request.
    assert [path for path, _ in seen] == [f"/v1/projects/{PROJECT}/instances"] * 2
    assert seen[0][1] != seen[1][1]
    lasting = Cloud()
    session = SpannerSession(SpannerAccount(account=ACCOUNT), lasting, transport=google(handler))
    await session.instances()
    await session.instances()
    assert lasting.asked == 1
    session = SpannerSession(SpannerAccount(account=ACCOUNT), Cloud(project=None), transport=google(handler))
    with pytest.raises(AdapterError, match="write the project"):
        await session.instances()


async def test_a_dropped_session_is_made_again_and_kept_ones_are_deleted_on_close() -> None:
    made: list[str] = []
    deleted: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/sessions"):
            made.append(f"s{len(made)}")
            return httpx.Response(200, json={"name": f"projects/p/instances/i/databases/d/sessions/{made[-1]}"})
        if request.method == "DELETE":
            deleted.append(path.rsplit("/", 1)[-1])
            return httpx.Response(200, json={})
        if path.endswith("s0:executeSql"):
            return httpx.Response(404, json={"error": {"code": 404, "message": "Session not found: s0", "status": "NOT_FOUND"}})
        return httpx.Response(200, json={"metadata": {"rowType": {"fields": [{"name": "x", "type": {"code": "INT64"}}]}}, "rows": [["1"]]})

    store = ResourceStore(max_entries=4, max_idle_seconds=600)
    options = SpannerAccount(account=ACCOUNT, project="project-abcdef")
    pooling = Pooling(store=store, connector_id=uuid.uuid4())
    first = SpannerSession(options, Cloud(), pooling, google(handler))
    assert (await first.query("i", "d", "SELECT 1")).rows == [["1"]]
    # A second request's session object finds the kept Spanner session.
    second = SpannerSession(options, Cloud(), pooling, google(handler))
    await second.query("i", "d", "SELECT 1")
    assert made == ["s0", "s1"]
    await store.aclose()
    assert deleted == ["s1"]


async def test_where_nothing_is_kept_each_call_has_a_session_of_its_own() -> None:
    made: list[str] = []
    deleted: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/sessions"):
            made.append(f"s{len(made)}")
            return httpx.Response(200, json={"name": f"projects/p/instances/i/databases/d/sessions/{made[-1]}"})
        if request.method == "DELETE":
            deleted.append(request.url.path.rsplit("/", 1)[-1])
            return httpx.Response(200, json={})
        return httpx.Response(200, json={"metadata": {"rowType": {"fields": []}}})

    session = SpannerSession(SpannerAccount(account=ACCOUNT, project="project-abcdef"), Cloud(), transport=google(handler))
    await session.query("i", "d", "SELECT 1")
    await session.query("i", "d", "SELECT 1")
    assert made == ["s0", "s1"] and deleted == ["s0", "s1"]


# --- the emulator, both dialects ----------------------------------------------------------


def _adapter(stand: Stand) -> SpannerAdapter:
    store = ResourceStore(max_entries=4, max_idle_seconds=600)
    return SpannerAdapter(
        SpannerEmulator(endpoint=stand.url, project=stand.project),
        pooling=Pooling(store=store, connector_id=uuid.uuid4()),
    )


async def test_the_emulator_is_checked_and_browsed(spanner_stand: Stand) -> None:  # noqa: F811
    adapter = _adapter(spanner_stand)
    assert (await adapter.check_connection()).ok
    assert spanner_stand.instance in [node.name for node in await adapter.list_children(None)]
    databases = [node.name for node in await adapter.list_children(spanner_stand.instance)]
    assert {spanner_stand.google, spanner_stand.postgres} <= set(databases)
    # A database is a folder of schemas, its own one first; a table sits in its schema.
    google_children = await adapter.list_children(database_id(spanner_stand.instance, spanner_stand.google))
    assert [(node.kind, node.id, node.name) for node in google_children] == [
        ("schema", schema_id(spanner_stand.instance, spanner_stand.google, ""), "Default schema"),
        ("schema", schema_id(spanner_stand.instance, spanner_stand.google, "shop"), "shop"),
    ]
    own = await adapter.list_children(schema_id(spanner_stand.instance, spanner_stand.google, ""))
    assert [(node.kind, node.name) for node in own] == [
        ("table", "Albums"),
        ("table", "Concerts"),
        ("view", "SingerNames"),
        ("table", "Singers"),
    ]
    postgres_children = await adapter.list_children(database_id(spanner_stand.instance, spanner_stand.postgres))
    assert [node.id for node in postgres_children] == [
        schema_id(spanner_stand.instance, spanner_stand.postgres, "public"),
        schema_id(spanner_stand.instance, spanner_stand.postgres, "shop"),
    ]
    shop = await adapter.list_children(schema_id(spanner_stand.instance, spanner_stand.google, "shop"))
    assert [node.name for node in shop] == ["Items"]
    items = table_id(spanner_stand.instance, spanner_stand.google, "shop", "Items")
    assert [node.name for node in await adapter.path_to(items)] == [
        spanner_stand.instance,
        spanner_stand.google,
        "shop",
        "Items",
    ]
    with pytest.raises(NodeNotFound):
        await adapter.path_to(table_id(spanner_stand.instance, spanner_stand.google, "", "Nope"))
    with pytest.raises(NodeNotFound):
        await adapter.list_children(database_id(spanner_stand.instance, "nope"))
    with pytest.raises(NodeNotFound):
        await adapter.list_children("nope")


async def test_a_table_is_described_with_its_key_indexes_and_references(spanner_stand: Stand) -> None:  # noqa: F811
    adapter = _adapter(spanner_stand)
    singers = await adapter.relation_model(table_id(spanner_stand.instance, spanner_stand.google, "", "Singers"))
    by_name = {column.name: column for column in singers.columns}
    assert by_name["FirstName"].type.length == 1024
    assert by_name["LastName"].default == '"none"' and not by_name["LastName"].nullable
    assert by_name["FullName"].generated is not None
    assert by_name["Tags"].type.category == "array"
    albums = await adapter.relation_model(table_id(spanner_stand.instance, spanner_stand.google, "", "Albums"))
    assert [index.name for index in albums.indexes] == ["PRIMARY_KEY", "AlbumsByTitle"]
    assert albums.indexes[0].columns == ["SingerId", "AlbumId"]
    concerts = await adapter.relation_model(table_id(spanner_stand.instance, spanner_stand.google, "", "Concerts"))
    foreign = [one for one in concerts.constraints if one.kind == "foreign_key"]
    assert foreign and foreign[0].target_node_id == table_id(spanner_stand.instance, spanner_stand.google, "", "Singers")
    summary = await adapter.node_summary(table_id(spanner_stand.instance, spanner_stand.google, "", "Albums"))
    assert summary.contents is not None and summary.contents.comment == "Interleaved in Singers"
    pg = await adapter.relation_model(table_id(spanner_stand.instance, spanner_stand.postgres, "public", "singers"))
    assert pg.schema_name == "public" and pg.columns[0].type.sql == "bigint"


async def test_pages_are_read_in_key_order_with_typed_filters(spanner_stand: Stand) -> None:  # noqa: F811
    adapter = _adapter(spanner_stand)
    singers = table_id(spanner_stand.instance, spanner_stand.google, "", "Singers")
    page = await adapter.fetch(FetchRequest(node_id=singers, limit=2))
    assert page.has_more and [row[0] for row in page.rows] == ["1", "2"]
    assert page.rows[0][8] == "0x0102" and page.rows[0][10] == "2026-01-02T03:04:05.123456789Z"
    assert page.rows[1][4] == "NaN"
    second = await adapter.fetch(FetchRequest(node_id=singers, limit=2, offset=2))
    assert [row[0] for row in second.rows] == ["3"] and not second.has_more
    filtered = await adapter.fetch(
        FetchRequest(
            node_id=singers,
            limit=10,
            filters=[ScalarFilter(column="Rating", op="gte", value="1"), NullFilter(column="FirstName", op="is_not_null")],
            sort=[Sort(column="LastName", descending=True)],
        )
    )
    assert [row[2] for row in filtered.rows] == ["Richards", "Int"]
    contains = await adapter.fetch(
        FetchRequest(node_id=singers, limit=10, filters=[ScalarFilter(column="LastName", op="contains", value="%")])
    )
    assert contains.rows == []
    pg = table_id(spanner_stand.instance, spanner_stand.postgres, "public", "singers")
    pg_page = await adapter.fetch(
        FetchRequest(node_id=pg, limit=10, filters=[ScalarFilter(column="price", op="eq", value="12.5")])
    )
    assert [row[0] for row in pg_page.rows] == ["1"] and pg_page.rows[0][7] == '{"a":1}'
    starts = await adapter.fetch(
        FetchRequest(node_id=pg, limit=10, filters=[ScalarFilter(column="last_name", op="starts_with", value="Ki")])
    )
    assert [row[0] for row in starts.rows] == ["2"]


async def test_a_filter_is_refused_before_spanner_is_asked(spanner_stand: Stand) -> None:  # noqa: F811
    adapter = _adapter(spanner_stand)
    singers = table_id(spanner_stand.instance, spanner_stand.google, "", "Singers")
    with pytest.raises(ValueError, match="Invalid value"):
        await adapter.fetch(FetchRequest(node_id=singers, filters=[ScalarFilter(column="SingerId", op="eq", value="x")]))
    with pytest.raises(ValueError, match="no column"):
        await adapter.fetch(FetchRequest(node_id=singers, filters=[ScalarFilter(column="Nope", op="eq", value="1")]))
    with pytest.raises(ValueError, match="Cannot sort"):
        await adapter.fetch(FetchRequest(node_id=singers, sort=[Sort(column="Tags")]))
    with pytest.raises(ValueError, match="Cannot filter"):
        await adapter.fetch(FetchRequest(node_id=singers, filters=[ScalarFilter(column="Tags", op="eq", value="1")]))


async def test_the_ddl_and_every_row_are_read(spanner_stand: Stand) -> None:  # noqa: F811
    adapter = _adapter(spanner_stand)
    albums = table_id(spanner_stand.instance, spanner_stand.google, "", "Albums")
    ddl = await adapter.read_content(ContentRequest(node_id=albums, representation="sql"))
    assert "INTERLEAVE IN PARENT Singers" in ddl.text and "AlbumsByTitle" in ddl.text  # type: ignore[union-attr] - SqlContent
    rows: list[list[str | None]] = []
    async for batch in adapter.export_rows(ExportRequest(node_id=albums, columns=["Title", "AlbumId"])):
        rows.extend(batch.rows)
    assert rows == [["Total Junk", "1"], ["Go Go", "2"]]


async def test_a_view_is_read_and_has_no_key(spanner_stand: Stand) -> None:  # noqa: F811
    adapter = _adapter(spanner_stand)
    view = table_id(spanner_stand.instance, spanner_stand.google, "", "SingerNames")
    model = await adapter.relation_model(view)
    assert model.kind == "view" and model.constraints == []
    page = await adapter.fetch(FetchRequest(node_id=view, limit=10))
    assert len(page.rows) == 3


