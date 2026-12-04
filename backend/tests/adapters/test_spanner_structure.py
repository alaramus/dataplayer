"""A Spanner table's columns, indexes and constraints changed, and the designer (D532)."""

import uuid

import pytest

from app.adapters.column_changes import (
    AddColumnRequest,
    ColumnDefaultRequest,
    ColumnNullabilityRequest,
    ColumnTypeBlocked,
    ColumnTypeChanged,
    ColumnTypeRequest,
    DropColumnRequest,
    NullabilityBlocked,
    NullabilityChanged,
)
from app.adapters.constraints import (
    ConstraintCreated,
    CreateConstraintRequest,
    DropConstraintRequest,
    ForeignKeySpec,
    RepeatingValues,
    UniqueConstraintSpec,
    UnmatchedRows,
)
from app.adapters.indexes import (
    CreateIndexRequest,
    DropIndexRequest,
    IndexBlocked,
    IndexCreated,
)
from app.adapters.query import QueryLimits, QueryRequest, StatementFinished
from app.adapters.resources import Pooling, ResourceStore
from app.adapters.spanner.adapter import SpannerAdapter
from app.adapters.spanner.ids import database_id, schema_id, table_id
from app.adapters.spanner.options import SpannerEmulator
from app.adapters.spanner.sql import Dialect
from app.adapters.spanner.types import parse_type
from app.adapters.spanner.vocabulary import literal
from app.adapters.table_design import (
    DesignColumn,
    DesignColumnType,
    DesignForeignKey,
    DesignIndex,
    DesignPrimaryKey,
    DesignUnique,
    IndexColumnKey,
    LiteralDefault,
    TableDefinition,
    TablePlanRequest,
)
from tests.adapters.spanner_stand import Stand, spanner_stand  # noqa: F401 - the fixture

LIMITS = QueryLimits(
    statement_timeout_seconds=30, script_timeout_seconds=60, max_statements=50, max_statement_bytes=100_000,
    max_result_rows=1000, max_result_bytes=1_000_000, max_cell_bytes=100_000, max_run_results=20,
    max_run_bytes=5_000_000, max_messages=100,
)


def _adapter(stand: Stand, database: str) -> SpannerAdapter:
    return SpannerAdapter(
        SpannerEmulator(endpoint=stand.url, project=stand.project, instance=stand.instance, database=database),
        pooling=Pooling(store=ResourceStore(max_entries=4, max_idle_seconds=600), connector_id=uuid.uuid4()),
    )


async def _run(adapter: SpannerAdapter, text: str) -> list[StatementFinished]:
    request = QueryRequest(text=text, mode="auto_commit", limits=LIMITS)
    return [event async for event in adapter.open_query(request).events() if isinstance(event, StatementFinished)]


def test_a_default_is_a_literal_of_its_type_in_either_dialect() -> None:
    google_sql, postgres = Dialect("google"), Dialect("postgres")
    assert literal(parse_type("STRING(MAX)", postgres=False), "it's", google_sql) == "'it\\'s'"
    assert literal(parse_type("character varying", postgres=True), "it's", postgres) == "'it''s'"
    assert literal(parse_type("NUMERIC", postgres=False), "1.50", google_sql) == "NUMERIC '1.50'"
    assert literal(parse_type("numeric", postgres=True), "1.50", postgres) == "'1.50'::numeric"
    assert literal(parse_type("BYTES(MAX)", postgres=False), "0x0102", google_sql) == "b'\\x01\\x02'"
    assert literal(parse_type("bytea", postgres=True), "0x0102", postgres) == "'\\x0102'::bytea"
    assert literal(parse_type("BOOL", postgres=False), "true", google_sql) == "TRUE"
    assert literal(parse_type("JSON", postgres=False), '{"a": 1}', google_sql) == "JSON '{\"a\": 1}'"
    with pytest.raises(ValueError):
        literal(parse_type("INT64", postgres=False), "1; DROP TABLE x", google_sql)
    with pytest.raises(ValueError):
        literal(parse_type("ARRAY<INT64>", postgres=False), "[1]", google_sql)


async def test_columns_change_and_keep_what_they_were_not_asked_to_lose(spanner_stand: Stand) -> None:  # noqa: F811
    adapter = _adapter(spanner_stand, spanner_stand.google)
    assert (await _run(adapter, "CREATE TABLE Shape1 (Id INT64 NOT NULL, Note STRING(10) DEFAULT ('n')) PRIMARY KEY (Id)"))[0].status == "succeeded"
    node = table_id(spanner_stand.instance, spanner_stand.google, "", "Shape1")
    model = await adapter.relation_model(node)
    assert model.column_changes_supported and "rename" not in model.column_operations
    await adapter.add_column(AddColumnRequest(node_id=node, name="Score", type_code="float64"))
    await adapter.add_column(AddColumnRequest(node_id=node, name="Tags", type_code="array_string"))
    with pytest.raises(ValueError, match="already has a column"):
        await adapter.add_column(AddColumnRequest(node_id=node, name="Note", type_code="string"))
    await _run(adapter, "INSERT INTO Shape1 (Id) VALUES (1); INSERT INTO Shape1 (Id, Note) VALUES (2, NULL)")
    blocked = await adapter.change_column_nullability(ColumnNullabilityRequest(node_id=node, name="Note", nullable=False))
    assert isinstance(blocked, NullabilityBlocked) and blocked.rows_without_value == 1
    await _run(adapter, "UPDATE Shape1 SET Note = 'filled' WHERE Id = 2")
    changed = await adapter.change_column_nullability(ColumnNullabilityRequest(node_id=node, name="Note", nullable=False))
    assert isinstance(changed, NullabilityChanged)
    note = next(column for column in (await adapter.relation_model(node)).columns if column.name == "Note")
    # Restated whole: the default survives the NOT NULL (checked to be lost otherwise).
    assert not note.nullable and note.default is not None
    with pytest.raises(ValueError, match="default first"):
        await adapter.change_column_type(ColumnTypeRequest(node_id=node, name="Note", type_code="bytes"))
    await adapter.change_column_default(ColumnDefaultRequest(node_id=node, name="Note", action="drop"))
    typed = await adapter.change_column_type(ColumnTypeRequest(node_id=node, name="Note", type_code="bytes"))
    assert isinstance(typed, ColumnTypeChanged)
    note = next(column for column in (await adapter.relation_model(node)).columns if column.name == "Note")
    assert note.type.sql == "BYTES(MAX)" and not note.nullable
    await _run(adapter, "UPDATE Shape1 SET Note = b'\\xff' WHERE Id = 1")
    refused = await adapter.change_column_type(ColumnTypeRequest(node_id=node, name="Note", type_code="string"))
    assert isinstance(refused, ColumnTypeBlocked) and refused.rows_not_convertible == 1
    with pytest.raises(ValueError, match="only between text and bytes"):
        await adapter.change_column_type(ColumnTypeRequest(node_id=node, name="Score", type_code="int64"))
    await adapter.change_column_default(ColumnDefaultRequest(node_id=node, name="Score", action="set", value="2.5"))
    with pytest.raises(ValueError, match="cannot hold that default"):
        await adapter.change_column_default(ColumnDefaultRequest(node_id=node, name="Score", action="set", value="x"))
    await adapter.change_column_default(ColumnDefaultRequest(node_id=node, name="Score", action="drop"))
    with pytest.raises(ValueError, match="primary key"):
        await adapter.drop_column(DropColumnRequest(node_id=node, name="Id"))
    await adapter.drop_column(DropColumnRequest(node_id=node, name="Tags"))
    assert (await _run(adapter, "DROP TABLE Shape1"))[0].status == "succeeded"


async def test_indexes_and_constraints_are_counted_first(spanner_stand: Stand) -> None:  # noqa: F811
    adapter = _adapter(spanner_stand, spanner_stand.google)
    await _run(adapter, "CREATE TABLE Shape2 (Id INT64 NOT NULL, Code STRING(10), SingerId INT64) PRIMARY KEY (Id)")
    node = table_id(spanner_stand.instance, spanner_stand.google, "", "Shape2")
    singers = table_id(spanner_stand.instance, spanner_stand.google, "", "Singers")
    await _run(adapter, "INSERT INTO Shape2 (Id, Code, SingerId) VALUES (1, 'a', 1), (2, 'a', 99)")
    blocked = await adapter.create_index(CreateIndexRequest(node_id=node, columns=["Code"], method="index", unique=True))
    assert isinstance(blocked, IndexBlocked) and blocked.duplicate_groups == 1
    plain = await adapter.create_index(CreateIndexRequest(node_id=node, columns=["Code"], method="null_filtered"))
    assert isinstance(plain, IndexCreated)
    repeating = await adapter.create_constraint(CreateConstraintRequest(node_id=node, constraint=UniqueConstraintSpec(columns=["Code"])))
    assert isinstance(repeating, RepeatingValues)
    unmatched = await adapter.create_constraint(
        CreateConstraintRequest(node_id=node, constraint=ForeignKeySpec(columns=["SingerId"], target_node_id=singers, target_columns=["SingerId"]))
    )
    assert isinstance(unmatched, UnmatchedRows) and unmatched.rows == 1
    await _run(adapter, "DELETE FROM Shape2 WHERE Id = 2")
    created = await adapter.create_constraint(
        CreateConstraintRequest(
            node_id=node,
            constraint=ForeignKeySpec(columns=["SingerId"], target_node_id=singers, target_columns=["SingerId"], on_delete="cascade"),
        )
    )
    assert isinstance(created, ConstraintCreated)
    model = await adapter.relation_model(node)
    assert any(one.kind == "foreign_key" and one.on_delete == "cascade" for one in model.constraints)
    with pytest.raises(ValueError, match="Drop what uses"):
        await adapter.drop_column(DropColumnRequest(node_id=node, name="Code"))
    await adapter.drop_constraint(DropConstraintRequest(node_id=node, name=created.name))
    await adapter.drop_index(DropIndexRequest(node_id=node, name=plain.name))
    assert (await _run(adapter, "DROP TABLE Shape2"))[0].status == "succeeded"


def _definition(name: str) -> TableDefinition:
    return TableDefinition(
        name=name,
        columns=[
            DesignColumn(id="c1", name="Id", type=DesignColumnType(code="int64")),
            DesignColumn(id="c2", name="Title", type=DesignColumnType(code="string", length=100), not_null=True),
            DesignColumn(id="c3", name="Score", type=DesignColumnType(code="numeric"), generation=LiteralDefault(value="1.5")),
            DesignColumn(id="c4", name="SingerId", type=DesignColumnType(code="int64")),
            DesignColumn(id="c5", name="Tags", type=DesignColumnType(code="string", dimensions=1)),
        ],
        primary_key=DesignPrimaryKey(column_ids=["c1"]),
        unique_constraints=[DesignUnique(id="u1", column_ids=["c2"])],
        indexes=[DesignIndex(id="i1", method="index", keys=[IndexColumnKey(column_id="c3", direction="desc")], include_column_ids=["c2"])],
    )


async def test_the_designer_plans_and_makes_a_table_with_its_indexes(spanner_stand: Stand) -> None:  # noqa: F811
    adapter = _adapter(spanner_stand, spanner_stand.google)
    database = schema_id(spanner_stand.instance, spanner_stand.google, "")
    options = await adapter.table_design_options(database)
    # A database is a folder of schemas: a table is made in one of them.
    assert not (await adapter.table_design_options(database_id(spanner_stand.instance, spanner_stand.google))).supported
    assert options.supported and {one.code for one in options.types} >= {"int64", "string", "json"}
    definition = _definition("Designed1")
    definition.foreign_keys = [
        DesignForeignKey(
            id="f1",
            column_ids=["c4"],
            target_node_id=table_id(spanner_stand.instance, spanner_stand.google, "", "Singers"),
            target_columns=["SingerId"],
        )
    ]
    plan = await adapter.plan_table(TablePlanRequest(node_id=database, definition=definition))
    assert not plan.problems and plan.fingerprint
    assert "PRIMARY KEY (`Id`)" in plan.statements[0].sql and "DEFAULT (NUMERIC '1.5')" in plan.statements[0].sql
    assert any("STORING (`Title`)" in one.sql for one in plan.statements)
    action = adapter.action("create_table")
    result = await action.perform(database, {"definition": definition.model_dump(mode="json"), "fingerprint": plan.fingerprint})
    assert result.made_node_ids == [table_id(spanner_stand.instance, spanner_stand.google, "", "Designed1")]
    model = await adapter.relation_model(result.made_node_ids[0])
    assert {index.name for index in model.indexes} >= {"PRIMARY_KEY", "UX_Designed1_Title", "IX_Designed1_Score"}
    again = await adapter.plan_table(TablePlanRequest(node_id=database, definition=definition))
    assert again.problems and again.problems[0].kind == "conflict"
    await _run(adapter, "DROP INDEX UX_Designed1_Title; DROP INDEX IX_Designed1_Score; DROP TABLE Designed1")


async def test_the_designer_says_what_spanner_has_not_got(spanner_stand: Stand) -> None:  # noqa: F811
    adapter = _adapter(spanner_stand, spanner_stand.google)
    database = schema_id(spanner_stand.instance, spanner_stand.google, "")
    definition = _definition("Designed2")
    definition.primary_key = None
    definition.columns[2].type = DesignColumnType(code="numeric", precision=10)
    plan = await adapter.plan_table(TablePlanRequest(node_id=database, definition=definition))
    messages = " ".join(problem.message for problem in plan.problems)
    assert "primary key" in messages and "length, precision or scale" in messages


async def test_a_postgresql_table_is_designed_in_its_dialect_in_a_schema(spanner_stand: Stand) -> None:  # noqa: F811
    adapter = _adapter(spanner_stand, spanner_stand.postgres)
    shop = schema_id(spanner_stand.instance, spanner_stand.postgres, "shop")
    definition = _definition("designed3")
    # Spanner's PostgreSQL indexes no numeric (checked): said in the plan.
    refused = await adapter.plan_table(TablePlanRequest(node_id=shop, definition=definition))
    assert any("index cannot hold" in problem.message for problem in refused.problems)
    definition.indexes[0].keys = [IndexColumnKey(column_id="c4", direction="desc")]
    plan = await adapter.plan_table(TablePlanRequest(node_id=shop, definition=definition))
    assert not plan.problems
    assert plan.statements[0].sql.startswith('CREATE TABLE "shop"."designed3"')
    assert "DEFAULT '1.5'::numeric" in plan.statements[0].sql and 'PRIMARY KEY ("Id")' in plan.statements[0].sql
    result = await adapter.action("create_table").perform(
        shop, {"definition": definition.model_dump(mode="json"), "fingerprint": plan.fingerprint}
    )
    node = result.made_node_ids[0]
    assert node == table_id(spanner_stand.instance, spanner_stand.postgres, "shop", "designed3")
    blocked = await adapter.change_column_nullability(ColumnNullabilityRequest(node_id=node, name="Score", nullable=False))
    assert isinstance(blocked, NullabilityChanged)
    with pytest.raises(ValueError, match="indexes over this column"):
        await adapter.change_column_type(ColumnTypeRequest(node_id=node, name="Title", type_code="bytes"))
    await adapter.drop_index(DropIndexRequest(node_id=node, name="UX_designed3_Title"))
    await adapter.change_column_type(ColumnTypeRequest(node_id=node, name="Title", type_code="bytes"))
    model = await adapter.relation_model(node)
    assert next(column for column in model.columns if column.name == "Title").type.sql == "bytea"
