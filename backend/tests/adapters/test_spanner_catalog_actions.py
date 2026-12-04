"""Spanner's System reports, search, a table from rows and the catalog's actions (D533)."""

import uuid
from typing import Any

import httpx
import pytest

from app.adapters.actions import (
    ActionDownload,
    ActionRefused,
    ProducesDownload,
    TakesFile,
)
from app.adapters.catalog import ReportNode, SchemaNode
from app.adapters.export import ExportRequest
from app.adapters.fetch import FetchRequest
from app.adapters.protocol import (
    EnumeratesNames,
    SearchesColumns,
    SupportsExport,
    SupportsNodeSearch,
)
from app.adapters.query import QueryLimits, QueryRequest, StatementFinished
from app.adapters.relation_changes import (
    CreateRelationRequest,
    NewColumn,
    RelationCreated,
)
from app.adapters.resources import Pooling, ResourceStore
from app.adapters.search import NodeSearchRequest, SearchBounds
from app.adapters.spanner.adapter import SpannerAdapter
from app.adapters.spanner.ids import database_id, instance_id, schema_id, table_id
from app.adapters.spanner.options import SpannerEmulator
from app.adapters.spanner.reports import SECTION_ID, operation_rows
from app.adapters.update import ValuesRejected
from tests.adapters.spanner_stand import Stand, spanner_stand  # noqa: F401 - the fixture

LIMITS = QueryLimits(
    statement_timeout_seconds=30, script_timeout_seconds=60, max_statements=50, max_statement_bytes=100_000,
    max_result_rows=1000, max_result_bytes=1_000_000, max_cell_bytes=100_000, max_run_results=20,
    max_run_bytes=5_000_000, max_messages=100,
)


class Upload:
    """The smallest thing that satisfies FilePayload."""

    def __init__(self, body: bytes, filename: str | None = "codes.csv") -> None:
        self.filename = filename
        self._body = body

    async def read(self, size: int) -> bytes:
        chunk, self._body = self._body[:size], self._body[size:]
        return chunk


def _adapter(stand: Stand, database: str = "") -> SpannerAdapter:
    return SpannerAdapter(
        SpannerEmulator(endpoint=stand.url, project=stand.project, instance=stand.instance, database=database),
        pooling=Pooling(store=ResourceStore(max_entries=4, max_idle_seconds=600), connector_id=uuid.uuid4()),
    )


async def _run(adapter: SpannerAdapter, text: str) -> list[StatementFinished]:
    request = QueryRequest(text=text, mode="auto_commit", limits=LIMITS)
    return [event async for event in adapter.open_query(request).events() if isinstance(event, StatementFinished)]


async def _perform(adapter: SpannerAdapter, name: str, node_id: str | None, raw: dict[str, Any]) -> Any:
    return await adapter.action(name).perform(node_id, raw)


def _unique(stem: str) -> str:
    return f"{stem}{uuid.uuid4().hex[:6]}"


def test_the_type_claims_search_and_export(spanner_stand: Stand) -> None:  # noqa: F811
    adapter = _adapter(spanner_stand)
    for capability in (SupportsExport, SupportsNodeSearch, SearchesColumns, EnumeratesNames):
        assert isinstance(adapter, capability)


async def test_the_system_section_comes_first_and_holds_the_reports(spanner_stand: Stand) -> None:  # noqa: F811
    adapter = _adapter(spanner_stand)
    roots = await adapter.list_children(None)
    assert roots[0].id == SECTION_ID and isinstance(roots[0], ReportNode)
    reports = await adapter.list_children(SECTION_ID)
    assert [node.id.rsplit("/", 1)[-1] for node in reports] == [
        "instances", "databases", "operations", "queries", "active", "table_sizes",
    ]
    assert [node.id for node in await adapter.path_to(f"{SECTION_ID}/databases")] == [SECTION_ID, f"{SECTION_ID}/databases"]
    assert await adapter.available(f"{SECTION_ID}/databases") == []


async def test_the_reports_read_instances_databases_and_ddl(spanner_stand: Stand) -> None:  # noqa: F811
    adapter = _adapter(spanner_stand)
    instances = await adapter.fetch(FetchRequest(node_id=f"{SECTION_ID}/instances"))
    assert [row[0] for row in instances.rows] == [spanner_stand.instance]
    assert instances.rows[0][5] == "1000"
    databases = await adapter.fetch(FetchRequest(node_id=f"{SECTION_ID}/databases"))
    dialects = {row[1]: row[2] for row in databases.rows}
    assert dialects[spanner_stand.google] == "GoogleSQL" and dialects[spanner_stand.postgres] == "PostgreSQL"
    operations = await adapter.fetch(FetchRequest(node_id=f"{SECTION_ID}/operations", limit=500))
    statements = [row[3] or "" for row in operations.rows if row[1] == spanner_stand.postgres]
    assert any(statement.startswith("CREATE SCHEMA shop") for statement in statements)
    assert all(row[2] is not None for row in operations.rows if row[1] == spanner_stand.postgres)
    queries = await adapter.fetch(FetchRequest(node_id=f"{SECTION_ID}/queries"))
    assert queries.rows == [] and queries.update_reason == "The Spanner emulator keeps no statistics"
    exported = [batch async for batch in adapter.export_rows(ExportRequest(node_id=f"{SECTION_ID}/databases", columns=["database", "dialect"]))]
    assert [spanner_stand.google, "GoogleSQL"] in [row for batch in exported for row in batch.rows]


def test_a_refused_ddl_statement_carries_the_error_and_no_moment() -> None:
    rows = operation_rows(
        "i",
        "d",
        {
            "name": "projects/p/instances/i/databases/d/operations/o1",
            "metadata": {
                "@type": "type.googleapis.com/google.spanner.admin.database.v1.UpdateDatabaseDdlMetadata",
                "statements": ["CREATE TABLE A", "CREATE TABLE B", "CREATE TABLE C"],
                "commitTimestamps": ["2026-12-01T10:00:00Z"],
            },
            "done": True,
            "error": {"code": 3, "message": "B is wrong"},
        },
    )
    assert [(row[2], row[3], row[5]) for row in rows] == [
        ("2026-12-01T10:00:00Z", "CREATE TABLE A", None),
        (None, "CREATE TABLE B", "B is wrong"),
        (None, "CREATE TABLE C", None),
    ]


async def test_search_finds_tables_schemas_and_columns(spanner_stand: Stand) -> None:  # noqa: F811
    adapter = _adapter(spanner_stand)
    found = await adapter.search_nodes(NodeSearchRequest(query="singers", limit=20))
    ids = {match.node.id for match in found.matches}
    assert table_id(spanner_stand.instance, spanner_stand.google, "", "Singers") in ids
    assert table_id(spanner_stand.instance, spanner_stand.postgres, "public", "singers") in ids
    inside = await adapter.search_nodes(
        NodeSearchRequest(query="items", node_id=schema_id(spanner_stand.instance, spanner_stand.postgres, "shop"), limit=20)
    )
    assert [match.node.id for match in inside.matches] == [table_id(spanner_stand.instance, spanner_stand.postgres, "shop", "items")]
    assert inside.matches[0].location == f"{spanner_stand.instance}.{spanner_stand.postgres}.shop"
    schemas = await adapter.search_nodes(NodeSearchRequest(query="shop", node_id=database_id(spanner_stand.instance, spanner_stand.google), limit=20))
    assert schema_id(spanner_stand.instance, spanner_stand.google, "shop") in {match.node.id for match in schemas.matches}
    # Scoped to the stand: the emulator may hold other runs' databases.
    columns = await adapter.search_columns(
        NodeSearchRequest(query="venue", node_id=database_id(spanner_stand.instance, spanner_stand.google), limit=20)
    )
    assert [(match.node.id, match.excerpt) for match in columns.matches] == [
        (table_id(spanner_stand.instance, spanner_stand.google, "", "Concerts"), "Venue")
    ]
    reports = await adapter.search_nodes(NodeSearchRequest(query="databases", node_id=SECTION_ID, limit=5))
    assert [match.node.id for match in reports.matches] == [f"{SECTION_ID}/databases"]
    with pytest.raises(ValueError):
        await adapter.search_nodes(
            NodeSearchRequest(query="x", node_id=table_id(spanner_stand.instance, spanner_stand.google, "", "Singers"), limit=5)
        )


async def test_every_name_is_enumerated(spanner_stand: Stand) -> None:  # noqa: F811
    adapter = _adapter(spanner_stand)
    names = [name async for batch in adapter.enumerate_names(10_000, SearchBounds.within(30)) for name in batch.names]
    ids = {name.node.id for name in names}
    assert instance_id(spanner_stand.instance) in ids
    assert database_id(spanner_stand.instance, spanner_stand.postgres) in ids
    assert schema_id(spanner_stand.instance, spanner_stand.google, "shop") in ids
    assert table_id(spanner_stand.instance, spanner_stand.google, "shop", "Items") in ids


async def test_databases_are_made_and_dropped_in_either_dialect(spanner_stand: Stand) -> None:  # noqa: F811
    adapter = _adapter(spanner_stand)
    instance = instance_id(spanner_stand.instance)
    names = [m.name for m in await adapter.available(instance)]
    assert names == ["create_database"]
    google, postgres = _unique("mk_g"), _unique("mk_p")
    made = await _perform(adapter, "create_database", instance, {"name": google})
    assert made.made_node_ids == [database_id(spanner_stand.instance, google)]
    await _perform(adapter, "create_database", instance, {"name": postgres, "dialect": "postgres"})
    with pytest.raises(ActionRefused, match="already there"):
        await _perform(adapter, "create_database", instance, {"name": postgres})
    databases = await adapter.fetch(FetchRequest(node_id=f"{SECTION_ID}/databases"))
    assert {row[1]: row[2] for row in databases.rows}[postgres] == "PostgreSQL"
    node = database_id(spanner_stand.instance, postgres)
    offered = {action.name for action in await adapter.available(node)}
    assert offered == {"create_schema", "drop_database", "describe_model"}
    own = {action.name for action in await adapter.available(schema_id(spanner_stand.instance, postgres, "public"))}
    assert {"create_table", "load_csv"} <= own and "drop_schema" not in own
    await _perform(adapter, "create_schema", node, {"name": "inside"})
    shop = schema_id(spanner_stand.instance, postgres, "inside")
    offered = {action.name for action in await adapter.available(shop)}
    assert "drop_schema" in offered and "drop_database" not in offered and "create_schema" not in offered
    await _run(_adapter(spanner_stand, postgres), "CREATE TABLE inside.t (id bigint PRIMARY KEY)")
    blocked = await adapter.action("drop_schema").preview(shop, {})
    assert blocked.blocked and blocked.items == ["t"]
    preview = await adapter.action("drop_database").preview(node, {})
    assert not preview.blocked and preview.items == ["Drop 1 tables and their rows"]
    for name in (google, postgres):
        await _perform(adapter, "drop_database", database_id(spanner_stand.instance, name), {})
    left = {child.name for child in await adapter.list_children(instance)}
    assert google not in left and postgres not in left


async def test_an_empty_schema_is_dropped(spanner_stand: Stand) -> None:  # noqa: F811
    adapter = _adapter(spanner_stand)
    node = database_id(spanner_stand.instance, spanner_stand.google)
    name = _unique("Spare")
    await _perform(adapter, "create_schema", node, {"name": name})
    with pytest.raises(ActionRefused, match="already exists"):
        await _perform(adapter, "create_schema", node, {"name": name.lower()})
    await _perform(adapter, "drop_schema", schema_id(spanner_stand.instance, spanner_stand.google, name), {})
    assert name not in {child.name for child in await adapter.list_children(node) if isinstance(child, SchemaNode)}


async def test_a_table_is_renamed_where_its_dialect_keeps_it_in_place(spanner_stand: Stand) -> None:  # noqa: F811
    google = _adapter(spanner_stand, spanner_stand.google)
    first = _unique("Ren")
    await _run(google, f"CREATE TABLE shop.{first} (Id INT64 NOT NULL) PRIMARY KEY (Id)")
    node = table_id(spanner_stand.instance, spanner_stand.google, "shop", first)
    preview = await google.action("rename_relation").preview(node, {"new_name": first + "x"})
    assert preview.items == [f"ALTER TABLE `shop`.`{first}` RENAME TO `shop`.`{first}x`"]
    result = await _perform(google, "rename_relation", node, {"new_name": first + "x"})
    assert result.replacement.new_node_id == table_id(spanner_stand.instance, spanner_stand.google, "shop", first + "x")
    assert (await google.path_to(result.replacement.new_node_id))[-1].name == first + "x"
    with pytest.raises(ActionRefused, match="already has a relation"):
        await _perform(google, "rename_relation", result.replacement.new_node_id, {"new_name": "Items"})
    postgres = _adapter(spanner_stand, spanner_stand.postgres)
    with pytest.raises(ActionRefused, match="out of its schema"):
        await _perform(postgres, "rename_relation", table_id(spanner_stand.instance, spanner_stand.postgres, "shop", "items"), {"new_name": "things"})
    own = _unique("ren")
    await _run(postgres, f"CREATE TABLE {own} (id bigint PRIMARY KEY)")
    renamed = await _perform(postgres, "rename_relation", table_id(spanner_stand.instance, spanner_stand.postgres, "public", own), {"new_name": own + "x"})
    assert (await postgres.path_to(renamed.replacement.new_node_id))[-1].name == own + "x"


async def test_tables_are_dropped_with_their_indexes_children_first(spanner_stand: Stand) -> None:  # noqa: F811
    adapter = _adapter(spanner_stand, spanner_stand.google)
    parent, child, other = _unique("Par"), _unique("Chi"), _unique("Oth")
    finished = await _run(
        adapter,
        f"CREATE TABLE {parent} (Id INT64 NOT NULL, V STRING(MAX)) PRIMARY KEY (Id);\n"
        f"CREATE INDEX {parent}ByV ON {parent}(V);\n"
        f"CREATE TABLE {child} (Id INT64 NOT NULL, K INT64 NOT NULL) PRIMARY KEY (Id, K), INTERLEAVE IN PARENT {parent};\n"
        f"CREATE TABLE {other} (Id INT64 NOT NULL, P INT64, CONSTRAINT FK_{other} FOREIGN KEY (P) REFERENCES {parent} (Id)) PRIMARY KEY (Id)",
    )
    assert all(one.status == "succeeded" for one in finished)
    ids = {name: table_id(spanner_stand.instance, spanner_stand.google, "", name) for name in (parent, child, other)}
    with pytest.raises(ActionRefused, match="still needed"):
        await adapter.action("drop_relation").preview(ids[parent], {})
    preview = await adapter.action("drop_relation").preview_on_set([ids[parent], ids[child], ids[other]], {})
    assert preview.items.index(f"DROP TABLE `{child}`") < preview.items.index(f"DROP TABLE `{parent}`")
    assert preview.items.index(f"DROP TABLE `{other}`") < preview.items.index(f"DROP TABLE `{parent}`")
    assert f"DROP INDEX `{parent}ByV`" in preview.items
    await adapter.action("drop_relation").perform_on_set([ids[parent], ids[child], ids[other]], {})
    left = {node.name for node in await adapter.list_children(database_id(spanner_stand.instance, spanner_stand.google))}
    assert not {parent, child, other} & left


async def test_rows_become_a_table_keyed_by_their_first_column(spanner_stand: Stand) -> None:  # noqa: F811
    adapter = _adapter(spanner_stand, spanner_stand.postgres)
    parent = database_id(spanner_stand.instance, spanner_stand.postgres)
    options = await adapter.new_relation_options(parent)
    assert options.supported and options.text_type == "string"
    name = _unique("made")
    columns = [NewColumn(name="code", type_code="string"), NewColumn(name="n", type_code="int64")]
    refused = await adapter.create_relation(
        CreateRelationRequest(parent_node_id=parent, name=name, columns=columns, rows=[["a", "1"], ["a", "2"], [None, "x"]])
    )
    assert isinstance(refused, ValuesRejected)
    assert {(cell.row, cell.column) for cell in refused.cells} == {(1, "code"), (2, "code"), (2, "n")}
    assert name not in {node.name for node in await adapter.list_children(parent)}
    made = await adapter.create_relation(
        CreateRelationRequest(parent_node_id=parent, name=name, columns=columns, rows=[["a", "1"], ["b", None]])
    )
    assert isinstance(made, RelationCreated) and made.inserted == 2
    page = await adapter.fetch(FetchRequest(node_id=made.node.id))
    assert page.rows == [["a", "1"], ["b", None]]
    model = await adapter.relation_model(made.node.id)
    assert [constraint.columns for constraint in model.constraints if constraint.kind == "primary_key"] == [["code"]]


async def test_a_csv_file_becomes_a_table_in_a_schema(spanner_stand: Stand) -> None:  # noqa: F811
    adapter = _adapter(spanner_stand, spanner_stand.google)
    action = adapter.action("load_csv")
    assert isinstance(action, TakesFile)
    shop = schema_id(spanner_stand.instance, spanner_stand.google, "shop")
    name = _unique("Codes")
    result = await action.perform_with_file(shop, {"name": name}, Upload(b"code,label\nA1,first\nB2,second\n"))
    assert result.made_node_ids == [table_id(spanner_stand.instance, spanner_stand.google, "shop", name)]
    page = await adapter.fetch(FetchRequest(node_id=result.made_node_ids[0]))
    assert page.rows == [["A1", "first"], ["B2", "second"]]
    with pytest.raises(ActionRefused, match="the key"):
        await action.perform_with_file(shop, {"name": _unique("Twice")}, Upload(b"code,label\nA1,x\nA1,y\n"))


async def test_the_model_is_written_out(spanner_stand: Stand) -> None:  # noqa: F811
    adapter = _adapter(spanner_stand, spanner_stand.google)
    action = adapter.action("describe_model")
    assert isinstance(action, ProducesDownload)
    download = await action.download([schema_id(spanner_stand.instance, spanner_stand.google, "shop")], {"dialect": "dbml"})
    assert isinstance(download, ActionDownload)
    text = b"".join([chunk async for chunk in download.body]).decode()
    assert "Items" in text


async def test_the_lab_is_made_once_in_an_emulator_of_its_own(spanner_stand: Stand) -> None:  # noqa: F811
    project = f"lab{uuid.uuid4().hex[:8]}"
    adapter = SpannerAdapter(
        # As a service started here names it: `host:port`, no scheme (D80).
        SpannerEmulator(endpoint=spanner_stand.url.removeprefix("http://"), project=project, database="lab_google"),
        pooling=Pooling(store=ResourceStore(max_entries=4, max_idle_seconds=600), connector_id=uuid.uuid4()),
    )
    assert await adapter.install_sample_data() == "Instance lab with databases lab_google, lab_pg"
    assert await adapter.install_sample_data() == "The lab was already there"
    assert [node.name for node in await adapter.list_children(instance_id("lab"))] == ["lab_google", "lab_pg"]
    page = await adapter.fetch(FetchRequest(node_id=table_id("lab", "lab_pg", "public", "singers")))
    assert len(page.rows) == 3
    finished = await _run(adapter, "SELECT COUNT(*) FROM Albums")
    assert finished[0].status == "succeeded"


async def test_a_project_shows_only_its_own_instances(spanner_stand: Stand) -> None:  # noqa: F811
    """The emulator lists a project's instances with those of every project its name begins (checked)."""
    longer = f"{spanner_stand.project}x{uuid.uuid4().hex[:6]}"
    async with httpx.AsyncClient(base_url=spanner_stand.url + "/v1") as client:
        made = await client.post(
            f"/projects/{longer}/instances",
            json={"instanceId": "other", "instance": {"config": f"projects/{longer}/instanceConfigs/emulator-config", "displayName": "other", "nodeCount": 1}},
        )
        assert made.status_code == 200
    roots = await _adapter(spanner_stand).list_children(None)
    assert "other" not in {node.name for node in roots}
