"""BigQuery's structure: routines and models, columns, catalog actions, the designer (D486).

The emulator does not keep what DDL does (D489: `CREATE SCHEMA` makes no
dataset it lists, `ALTER TABLE` answers 200 and changes nothing), so Google is
a stub here that keeps datasets and tables and records every statement sent;
its answers are the ones the real API gave on 2026-11-28. The real project was
changed by hand through the same code the same day.
"""

import json
import uuid
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from app.adapters.actions import ActionRefused
from app.adapters.bigquery import session as session_module
from app.adapters.bigquery.adapter import BigqueryAdapter
from app.adapters.bigquery.definitions import model_ddl, routine_ddl
from app.adapters.bigquery.ids import (
    dataset_id,
    folder_id,
    member_id,
    named,
    project_id,
    table_id,
)
from app.adapters.bigquery.options import BigqueryAccount
from app.adapters.catalog import DirectoryNode, MlModelNode, RoutineNode
from app.adapters.cloud import AccountKind, IssuedSecret, SecretRequest
from app.adapters.column_changes import (
    AddColumnRequest,
    ColumnDefaultRequest,
    ColumnNullabilityRequest,
    ColumnTypeRequest,
    DropColumnRequest,
    RenameColumnRequest,
)
from app.adapters.content import ContentRequest, SqlContent
from app.adapters.expressions import FunctionCall
from app.adapters.protocol import NodeNotFound
from app.adapters.table_design import (
    DesignColumn,
    DesignColumnType,
    DesignEngine,
    DesignIndex,
    DesignPrimaryKey,
    EngineArgument,
    ExpressionDefault,
    IndexColumnKey,
    LiteralDefault,
    TableDefinition,
    TablePlanRequest,
)

P = "project-59ae1631-2b75-4a79-9d1"
DS = "dataplayer_test"

# `routines.get` and `models.get` as Google answered them (trimmed).
ADD_ONE = {
    "routineReference": {"projectId": P, "datasetId": DS, "routineId": "add_one"},
    "routineType": "SCALAR_FUNCTION",
    "language": "SQL",
    "arguments": [{"name": "x", "dataType": {"typeKind": "INT64"}}],
    "definitionBody": "x + 1",
    "returnType": {"typeKind": "INT64"},
}
JS_UPPER = {
    "routineReference": {"projectId": P, "datasetId": DS, "routineId": "js_upper"},
    "routineType": "SCALAR_FUNCTION",
    "language": "JAVASCRIPT",
    "arguments": [{"name": "s", "dataType": {"typeKind": "STRING"}}],
    "definitionBody": "return s.toUpperCase();",
    "returnType": {"typeKind": "STRING"},
}
PROC = {
    "routineReference": {"projectId": P, "datasetId": DS, "routineId": "proc"},
    "routineType": "PROCEDURE",
    "language": "SQL",
    "arguments": [
        {"name": "a", "mode": "IN", "dataType": {"typeKind": "INT64"}},
        {"name": "b", "mode": "OUT", "dataType": {"typeKind": "STRING"}},
    ],
    "definitionBody": "BEGIN SET b = CAST(a AS STRING); END",
}
MODEL = {
    "modelReference": {"projectId": P, "datasetId": DS, "modelId": "m"},
    "modelType": "LINEAR_REGRESSION",
    "trainingRuns": [{"trainingOptions": {"inputLabelColumns": ["y"]}}],
    "featureColumns": [{"name": "x", "type": {"typeKind": "FLOAT64"}}],
    "labelColumns": [{"name": "predicted_y", "type": {"typeKind": "FLOAT64"}}],
    "location": "US",
}


def _table(name: str, kind: str = "TABLE", **extra: Any) -> dict[str, Any]:
    return {
        "tableReference": {"projectId": P, "datasetId": DS, "tableId": name},
        "type": kind,
        "location": "US",
        "numRows": "3",
        "schema": {
            "fields": [
                {"name": "id", "type": "INTEGER", "mode": "REQUIRED"},
                {"name": "n", "type": "NUMERIC"},
                {"name": "s", "type": "STRING", "defaultValueExpression": "'x'"},
                {"name": "d", "type": "DATE"},
                {"name": "tags", "type": "STRING", "mode": "REPEATED"},
            ]
        },
        "timePartitioning": {"type": "DAY", "field": "d"},
        "clustering": {"fields": ["s"]},
        **extra,
    }


class Cloud:
    async def issue(
        self, account_id: uuid.UUID, kinds: tuple[AccountKind, ...], request: SecretRequest
    ) -> IssuedSecret:
        return IssuedSecret(value="token", expires_at=None, project=P)


class Google:
    """BigQuery's REST API as far as the structure slice asks it."""

    def __init__(self) -> None:
        self.datasets: dict[str, dict[str, Any]] = {DS: {"location": "US"}, "eu_data": {"location": "EU"}}
        self.tables: dict[tuple[str, str], dict[str, Any]] = {
            (DS, "t"): _table("t"),
            (DS, "v"): _table("v", "VIEW"),
            (DS, "snap"): _table("snap", "SNAPSHOT"),
        }
        self.routines: dict[str, Any] | None = {"add_one": ADD_ONE, "js_upper": JS_UPPER, "proc": PROC}
        self.models: dict[str, Any] = {"m": MODEL}
        # (sql, dry run, location)
        self.sent: list[tuple[str, bool, str]] = []
        self.copies: list[dict[str, Any]] = []
        # Queries answered with Google's rate limit before one goes through.
        self.limited = 0
        self.refuse: str | None = None

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix(f"/bigquery/v2/projects/{P}")
        if request.method == "POST" and path == "/queries":
            body = json.loads(request.content)
            self.sent.append((body["query"], body.get("dryRun") is True, body["location"]))
            if self.limited:
                self.limited -= 1
                return _refused(400, "jobRateLimitExceeded", "Job exceeded rate limits")
            if self.refuse:
                return _refused(400, "invalidQuery", self.refuse)
            return httpx.Response(200, json={"jobComplete": True, "statementType": "ALTER_TABLE", "rows": []})
        if request.method == "POST" and path == "/jobs":
            body = json.loads(request.content)
            self.copies.append(body)
            return httpx.Response(200, json={"jobReference": body["jobReference"]})
        if request.method == "GET" and path.startswith("/jobs/"):
            return httpx.Response(200, json={"status": {"state": "DONE"}})
        parts = path.strip("/").split("/")
        if parts == ["datasets"]:
            return _listing("datasets", [{"datasetReference": {"datasetId": name}} for name in self.datasets])
        if len(parts) >= 2 and parts[0] == "datasets":
            dataset = parts[1]
            if dataset not in self.datasets:
                return _refused(404, "notFound", "Not found")
            if len(parts) == 2:
                return httpx.Response(200, json=self.datasets[dataset])
            if parts[2] == "tables" and len(parts) == 3:
                return _listing("tables", [body for (where, _), body in self.tables.items() if where == dataset])
            if parts[2] == "tables":
                found = self.tables.get((dataset, parts[3]))
                return httpx.Response(200, json=found) if found else _refused(404, "notFound", "Not found")
            if parts[2] == "routines":
                if self.routines is None:
                    return httpx.Response(500, json={})
                if len(parts) == 3:
                    return _listing("routines", list(self.routines.values()) if dataset == DS else [])
                found = self.routines.get(parts[3])
                return httpx.Response(200, json=found) if found else _refused(404, "notFound", "Not found")
            if parts[2] == "models":
                if len(parts) == 3:
                    return _listing("models", list(self.models.values()) if dataset == DS else [])
                found = self.models.get(parts[3])
                return httpx.Response(200, json=found) if found else _refused(404, "notFound", "Not found")
        raise AssertionError(f"unexpected {request.method} {request.url}")

    @property
    def run(self) -> list[str]:
        """The statements really run, without their dry runs."""
        return [sql for sql, dry, _ in self.sent if not dry]


def _listing(key: str, items: list[Any]) -> httpx.Response:
    return httpx.Response(200, json={key: items})


def _refused(status: int, reason: str, message: str) -> httpx.Response:
    return httpx.Response(status, json={"error": {"code": status, "message": message, "errors": [{"reason": reason}]}})


def adapter(google: Google) -> BigqueryAdapter:
    return BigqueryAdapter(BigqueryAccount(account=str(uuid.uuid4()), project=P), Cloud(), httpx.MockTransport(google))


T = table_id(P, DS, "t")
PATH = f"`{P}`.`{DS}`.`t`"


# --- routines and models ---------------------------------------------------------


def test_a_folder_and_its_member_have_ids_no_table_could_have() -> None:
    assert named(folder_id(P, DS, "routines")).folder == "routines"
    member = named(member_id(P, DS, "models", "m"))
    assert (member.dataset, member.folder, member.member, member.table) == (DS, "models", "m", None)
    # A part that is not one of the two folders stays a table's name.
    assert named(f"{dataset_id(P, DS)}.@other").table == "@other"


async def test_a_dataset_shows_its_routines_and_models_folders_first() -> None:
    google = Google()
    source = adapter(google)
    children = await source.list_children(dataset_id(P, DS))
    assert [(node.kind, node.name) for node in children][:2] == [("directory", "Routines"), ("directory", "Models")]
    routines = await source.list_children(folder_id(P, DS, "routines"))
    assert [(node.name, node.summary) for node in routines if isinstance(node, RoutineNode)] == [
        ("add_one", "Function · SQL"),
        ("js_upper", "Function · JAVASCRIPT"),
        ("proc", "Procedure · SQL"),
    ]
    models = await source.list_children(folder_id(P, DS, "models"))
    assert [(node.name, node.summary) for node in models if isinstance(node, MlModelNode)] == [
        ("m", "LINEAR_REGRESSION")
    ]
    path = await source.path_to(member_id(P, DS, "routines", "proc"))
    assert [node.name for node in path] == [P, DS, "Routines", "proc"]
    with pytest.raises(NodeNotFound):
        await source.path_to(member_id(P, DS, "routines", "gone"))


async def test_a_folder_is_left_out_when_empty_or_refused() -> None:
    google = Google()
    google.models = {}
    # The emulator answers 500 for routines (D489).
    google.routines = None
    children = await adapter(google).list_children(dataset_id(P, DS))
    assert not any(isinstance(node, DirectoryNode) for node in children)


def test_a_routine_is_written_back_as_the_statement_that_makes_it() -> None:
    path = f"`{P}`.`{DS}`.`add_one`"
    assert routine_ddl(path, ADD_ONE) == f"CREATE FUNCTION {path}(`x` INT64)\nRETURNS INT64\nAS (\n  x + 1\n);"
    assert routine_ddl(path, JS_UPPER).endswith("RETURNS STRING\nLANGUAGE js\nAS r'''return s.toUpperCase();''';")
    assert routine_ddl(path, PROC) == (
        f"CREATE PROCEDURE {path}(`a` INT64, OUT `b` STRING)\nBEGIN SET b = CAST(a AS STRING); END;"
    )


def test_a_model_says_its_training_query_is_not_kept() -> None:
    text = model_ddl("`p`.`d`.`m`", MODEL)
    assert "-- Reads: `x` FLOAT64" in text and "-- Gives: `predicted_y` FLOAT64" in text
    assert 'model_type="LINEAR_REGRESSION"' in text and 'input_label_cols=["y"]' in text
    assert text.endswith("AS SELECT …;")


async def test_a_routines_content_is_its_ddl() -> None:
    content = await adapter(Google()).read_content(
        ContentRequest(node_id=member_id(P, DS, "models", "m"), representation="sql")
    )
    assert isinstance(content, SqlContent) and content.text.startswith("-- BigQuery does not keep")


# --- columns ---------------------------------------------------------------------


async def test_a_table_offers_its_columns_to_change_and_a_view_says_why_not() -> None:
    google = Google()
    source = adapter(google)
    table = await source.relation_model(T)
    assert table.column_changes_supported and table.column_operations == [
        "add",
        "drop",
        "rename",
        "default",
        "nullability",
        "type",
    ]
    assert "BIGNUMERIC" in {option.sql for option in table.column_type_options}
    view = await source.relation_model(table_id(P, DS, "v"))
    assert not view.column_changes_supported and view.column_changes_reason == "A view's columns are its query's"
    snapshot = await source.relation_model(table_id(P, DS, "snap"))
    assert snapshot.column_changes_reason == "A snapshot is read only"


async def test_each_column_change_is_one_alter_table_in_the_tables_location() -> None:
    google = Google()
    source = adapter(google)
    await source.add_column(AddColumnRequest(node_id=T, name="extra", type_code="timestamp"))
    await source.rename_column(RenameColumnRequest(node_id=T, name="n", new_name="amount"))
    await source.drop_column(DropColumnRequest(node_id=T, name="n"))
    await source.change_column_default(
        ColumnDefaultRequest(node_id=T, name="s", action="set", value='he said "hi"')
    )
    await source.change_column_default(ColumnDefaultRequest(node_id=T, name="s", action="drop"))
    await source.change_column_nullability(ColumnNullabilityRequest(node_id=T, name="id", nullable=True))
    changed = await source.change_column_type(ColumnTypeRequest(node_id=T, name="id", type_code="bignumeric"))
    assert changed.kind == "changed" and changed.type_sql == "BIGNUMERIC"
    assert google.run == [
        f"ALTER TABLE {PATH} ADD COLUMN `extra` TIMESTAMP",
        f"ALTER TABLE {PATH} RENAME COLUMN `n` TO `amount`",
        f"ALTER TABLE {PATH} DROP COLUMN `n`",
        f'ALTER TABLE {PATH} ALTER COLUMN `s` SET DEFAULT "he said \\"hi\\""',
        f"ALTER TABLE {PATH} ALTER COLUMN `s` DROP DEFAULT",
        f"ALTER TABLE {PATH} ALTER COLUMN `id` DROP NOT NULL",
        f"ALTER TABLE {PATH} ALTER COLUMN `id` SET DATA TYPE BIGNUMERIC",
    ]
    assert {location for _, _, location in google.sent} == {"US"}


@pytest.mark.parametrize(
    ("change", "refusal"),
    [
        (AddColumnRequest(node_id=T, name="x", type_code="text", nullable=False), "may be empty"),
        (AddColumnRequest(node_id=T, name="ID", type_code="text"), "already has a column"),
        (ColumnNullabilityRequest(node_id=T, name="n", nullable=False), "required once it is there"),
        (ColumnTypeRequest(node_id=T, name="id", type_code="text"), "only widens a type"),
        (ColumnTypeRequest(node_id=T, name="tags", type_code="text"), "only widens a type"),
        (DropColumnRequest(node_id=T, name="d"), "partitions or clusters"),
        (DropColumnRequest(node_id=T, name="s"), "partitions or clusters"),
        (ColumnDefaultRequest(node_id=T, name="id", action="set", value="1; DROP TABLE t"), "whole number"),
        (ColumnDefaultRequest(node_id=T, name="tags", action="set", value="a"), "written in the console"),
        (DropColumnRequest(node_id=table_id(P, DS, "v"), name="id"), "columns of a table only"),
    ],
)
async def test_what_bigquery_cannot_do_is_refused_before_it_is_sent(change: Any, refusal: str) -> None:
    google = Google()
    source = adapter(google)
    run: dict[type, Callable[[Any], Any]] = {
        AddColumnRequest: source.add_column,
        ColumnNullabilityRequest: source.change_column_nullability,
        ColumnTypeRequest: source.change_column_type,
        DropColumnRequest: source.drop_column,
        ColumnDefaultRequest: source.change_column_default,
    }
    with pytest.raises(ValueError, match=refusal):
        await run[type(change)](change)
    assert google.sent == []


async def test_googles_refusal_of_a_change_is_the_persons_to_read() -> None:
    google = Google()
    google.refuse = "Column n is used in a row access policy"
    with pytest.raises(ValueError, match="row access policy"):
        await adapter(google).drop_column(DropColumnRequest(node_id=T, name="n"))


async def test_a_change_waits_out_googles_limit_on_a_table(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(session_module, "RETRY_PAUSES", (0.0, 0.0, 0.0))
    google = Google()
    google.limited = 2
    await adapter(google).add_column(AddColumnRequest(node_id=T, name="extra", type_code="text"))
    assert len(google.run) == 3
    google.limited = 9
    with pytest.raises(session_module.RateLimited):
        await adapter(google).add_column(AddColumnRequest(node_id=T, name="extra", type_code="text"))


# --- catalog actions -------------------------------------------------------------


async def test_actions_are_offered_by_level() -> None:
    source = adapter(Google())
    assert [action.name for action in await source.available(project_id(P))] == ["create_dataset"]
    assert {action.name for action in await source.available(dataset_id(P, DS))} == {
        "create_table",
        "load_csv",
        "drop_dataset",
    }
    assert {action.name for action in await source.available(T)} == {
        "rename_relation",
        "copy_table",
        "set_table_options",
        "drop_relation",
    }
    assert await source.available(folder_id(P, DS, "routines")) == []
    assert await source.available(member_id(P, DS, "routines", "add_one")) == []


async def test_a_dataset_is_made_by_a_job_in_its_own_location() -> None:
    google = Google()
    source = adapter(google)
    make = source.action("create_dataset")
    raw = {"name": "fresh", "location": "EU", "default_table_expiration_days": 3, "description": 'a "b"'}
    preview = await make.preview(project_id(P), raw)  # type: ignore[attr-defined]
    statement = f'CREATE SCHEMA `{P}`.`fresh`\nOPTIONS(location="EU", default_table_expiration_days=3, description="a \\"b\\"")'
    assert preview.items == [statement]
    result = await make.perform(project_id(P), raw)  # type: ignore[attr-defined]
    assert result.made_node_ids == [dataset_id(P, "fresh")]
    assert google.sent[-1] == (statement, False, "EU")
    with pytest.raises(ActionRefused, match="already exists"):
        await make.preview(project_id(P), {**raw, "name": DS})  # type: ignore[attr-defined]
    with pytest.raises(ValueError):
        await make.preview(project_id(P), {**raw, "name": "a-b"})  # type: ignore[attr-defined]
    with pytest.raises(ValueError):
        await make.preview(project_id(P), {**raw, "location": "mars"})  # type: ignore[attr-defined]


async def test_a_dataset_that_holds_anything_is_dropped_only_when_ticked() -> None:
    google = Google()
    drop = adapter(google).action("drop_dataset")
    blocked = await drop.preview(dataset_id(P, DS), {})  # type: ignore[attr-defined]
    assert blocked.blocked and blocked.items == [
        "3 tables and views and their rows",
        "3 routines",
        "1 models",
    ]
    with pytest.raises(ActionRefused, match="not empty"):
        await drop.perform(dataset_id(P, DS), {})  # type: ignore[attr-defined]
    assert google.sent == []
    await drop.perform(dataset_id(P, DS), {"cascade": True})  # type: ignore[attr-defined]
    assert google.run == [f"DROP SCHEMA `{P}`.`{DS}` CASCADE"]
    empty = await drop.preview(dataset_id(P, "eu_data"), {})  # type: ignore[attr-defined]
    assert not empty.blocked and empty.summary == "Dataset eu_data is empty"


async def test_only_a_table_is_renamed() -> None:
    google = Google()
    rename = adapter(google).action("rename_relation")
    result = await rename.perform(T, {"new_name": "t 2"})  # type: ignore[attr-defined]
    assert google.run == [f"ALTER TABLE {PATH} RENAME TO `t 2`"]
    assert result.replacement is not None and result.replacement.new_node_id == table_id(P, DS, "t 2")
    with pytest.raises(ActionRefused, match="renames a table only"):
        await rename.preview(table_id(P, DS, "v"), {"new_name": "w"})  # type: ignore[attr-defined]
    with pytest.raises(ActionRefused, match="already has a relation"):
        await rename.preview(T, {"new_name": "snap"})  # type: ignore[attr-defined]


async def test_each_kind_of_table_is_dropped_by_its_own_statement() -> None:
    google = Google()
    drop = adapter(google).action("drop_relation")
    targets = [T, table_id(P, DS, "v"), table_id(P, DS, "snap")]
    preview = await drop.preview_on_set(targets, {})  # type: ignore[attr-defined]
    assert "without a transaction" in preview.summary
    await drop.perform_on_set(targets, {})  # type: ignore[attr-defined]
    assert google.run == [
        f"DROP TABLE {PATH}",
        f"DROP VIEW `{P}`.`{DS}`.`v`",
        f"DROP SNAPSHOT TABLE `{P}`.`{DS}`.`snap`",
    ]


async def test_a_copy_is_a_free_job_within_one_location() -> None:
    google = Google()
    copy = adapter(google).action("copy_table")
    hints = await copy.field_hints(T)  # type: ignore[attr-defined]
    assert hints.values == {"target_dataset": dataset_id(P, DS), "new_name": "t_copy"}
    result = await copy.perform(T, {"target_dataset": dataset_id(P, DS), "new_name": "t_copy"})  # type: ignore[attr-defined]
    assert result.made_node_ids == [table_id(P, DS, "t_copy")]
    job = google.copies[0]["configuration"]["copy"]
    assert job["destinationTable"] == {"projectId": P, "datasetId": DS, "tableId": "t_copy"}
    assert job["writeDisposition"] == "WRITE_EMPTY"
    with pytest.raises(ActionRefused, match="one location"):
        await copy.preview(T, {"target_dataset": dataset_id(P, "eu_data"), "new_name": "t"})  # type: ignore[attr-defined]
    with pytest.raises(ActionRefused, match="its own project"):
        await copy.preview(T, {"target_dataset": dataset_id("other", DS), "new_name": "x"})  # type: ignore[attr-defined]
    with pytest.raises(ActionRefused, match="a view has none"):
        await copy.preview(table_id(P, DS, "v"), {"target_dataset": "", "new_name": "x"})  # type: ignore[attr-defined]


async def test_options_are_set_together_and_an_empty_one_is_cleared() -> None:
    google = Google()
    google.tables[(DS, "t")]["labels"] = {"team": "data"}
    options = adapter(google).action("set_table_options")
    hints = await options.field_hints(T)  # type: ignore[attr-defined]
    assert hints.values["labels"] == "team=data"
    await options.perform(  # type: ignore[attr-defined]
        T, {"description": "d", "expires_at": "2030-01-01T02:00:00+02:00", "labels": "team=data\nenv=test"}
    )
    await options.perform(table_id(P, DS, "v"), {})  # type: ignore[attr-defined]
    assert google.run == [
        f'ALTER TABLE {PATH}\nSET OPTIONS(description="d", expiration_timestamp=TIMESTAMP "2030-01-01T00:00:00+00:00", '
        'labels=[("team", "data"), ("env", "test")])',
        f"ALTER VIEW `{P}`.`{DS}`.`v`\nSET OPTIONS(description=NULL, expiration_timestamp=NULL, labels=NULL)",
    ]
    with pytest.raises(ValueError, match="not a label"):
        await options.preview(T, {"labels": "Team=Data"})  # type: ignore[attr-defined]
    with pytest.raises(ActionRefused, match="set in the console"):
        await options.preview(table_id(P, DS, "snap"), {})  # type: ignore[attr-defined]


async def test_googles_refusal_in_a_rehearsal_stops_the_action() -> None:
    google = Google()
    google.refuse = "Cannot drop a table referenced by a materialized view"
    with pytest.raises(ActionRefused, match="materialized view"):
        await adapter(google).action("drop_relation").preview(T, {})  # type: ignore[attr-defined]
    assert google.run == []


# --- the designer ----------------------------------------------------------------


def _definition(**changes: Any) -> TableDefinition:
    base: dict[str, Any] = {
        "name": "events",
        "comment": "what happened",
        "columns": [
            DesignColumn(id="c1", name="id", type=DesignColumnType(code="int64"), not_null=True),
            DesignColumn(
                id="c2",
                name="label",
                type=DesignColumnType(code="text", length=40),
                generation=LiteralDefault(value="none"),
                comment="a label",
            ),
            DesignColumn(
                id="c3",
                name="at",
                type=DesignColumnType(code="timestamp"),
                generation=ExpressionDefault(expression=FunctionCall(function="now", arguments=[])),
            ),
            DesignColumn(id="c4", name="amount", type=DesignColumnType(code="numeric", precision=12, scale=2)),
            DesignColumn(id="c5", name="tags", type=DesignColumnType(code="text", dimensions=1)),
        ],
        "engine": DesignEngine(
            code="by_month",
            arguments=[
                EngineArgument(code="partition", column_ids=["c3"]),
                EngineArgument(code="cluster", column_ids=["c2", "c1"]),
            ],
        ),
    }
    return TableDefinition(**{**base, **changes})


async def test_the_designer_composes_one_create_table_with_its_layout() -> None:
    google = Google()
    source = adapter(google)
    options = await source.table_design_options(dataset_id(P, DS))
    assert options.supported and [engine.code for engine in options.engines][0] == "plain"
    assert all(not engine.sorted for engine in options.engines)
    plan = await source.plan_table(TablePlanRequest(node_id=dataset_id(P, DS), definition=_definition()))
    assert plan.problems == []
    assert plan.statements[0].sql == (
        f"CREATE TABLE `{P}`.`{DS}`.`events` (\n"
        "  `id` INT64 NOT NULL,\n"
        '  `label` STRING(40) DEFAULT "none" OPTIONS(description="a label"),\n'
        "  `at` TIMESTAMP DEFAULT CURRENT_TIMESTAMP(),\n"
        "  `amount` NUMERIC(12, 2),\n"
        "  `tags` ARRAY<STRING>\n"
        ")\n"
        "PARTITION BY TIMESTAMP_TRUNC(`at`, MONTH)\n"
        "CLUSTER BY `label`, `id`\n"
        'OPTIONS(description="what happened")'
    )
    google.tables[(DS, "events")] = _table("events")
    with pytest.raises(ActionRefused, match="already in that dataset"):
        await source.action("create_table").perform(  # type: ignore[attr-defined]
            dataset_id(P, DS), {"definition": _definition().model_dump(), "fingerprint": plan.fingerprint}
        )
    del google.tables[(DS, "events")]
    with pytest.raises(ActionRefused, match="changed since it was reviewed"):
        await source.action("create_table").perform(  # type: ignore[attr-defined]
            dataset_id(P, DS), {"definition": _definition(comment="other").model_dump(), "fingerprint": plan.fingerprint}
        )

    # Created, then found: the stub keeps the table once its statement ran.
    def keep(request: httpx.Request) -> httpx.Response:
        answer = google(request)
        if request.method == "POST" and request.url.path.endswith("/queries"):
            google.tables[(DS, "events")] = _table("events")
        return answer

    made = BigqueryAdapter(BigqueryAccount(account=str(uuid.uuid4()), project=P), Cloud(), httpx.MockTransport(keep))
    result = await made.action("create_table").perform(  # type: ignore[attr-defined]
        dataset_id(P, DS), {"definition": _definition().model_dump(), "fingerprint": plan.fingerprint}
    )
    assert result.made_node_ids == [table_id(P, DS, "events")]
    assert google.sent[-1][1:] == (False, "US")


@pytest.mark.parametrize(
    ("changes", "problem"),
    [
        ({"primary_key": DesignPrimaryKey(column_ids=["c1"])}, "does not enforce keys"),
        (
            {"indexes": [DesignIndex(id="i1", keys=[IndexColumnKey(column_id="c1")])]},
            "no indexes",
        ),
        (
            {
                "engine": DesignEngine(
                    code="plain", arguments=[EngineArgument(code="cluster", column_ids=["c1", "c2", "c3", "c4", "c5"])]
                )
            },
            "at most four",
        ),
        ({"engine": DesignEngine(code="by_hour", arguments=[])}, "one column to partition by"),
        (
            {"engine": DesignEngine(code="by_day", arguments=[EngineArgument(code="partition", column_ids=["c1"])])},
            "not a DATE",
        ),
        ({"engine": DesignEngine(code="mergetree")}, "does not offer"),
        (
            {"columns": [DesignColumn(id="c1", name="_PARTITIONTIME", type=DesignColumnType(code="date"))]},
            "for itself",
        ),
        (
            {
                "engine": None,
                "columns": [
                    DesignColumn(id="c1", name="Id", type=DesignColumnType(code="int64")),
                    DesignColumn(id="c2", name="id", type=DesignColumnType(code="text")),
                ],
            },
            "cannot both be called",
        ),
        (
            {
                "engine": None,
                "columns": [DesignColumn(id="c1", name="n", type=DesignColumnType(code="numeric", precision=40, scale=2))],
            },
            "29 digits",
        ),
    ],
)
async def test_what_bigquery_has_not_got_is_a_problem_in_the_plan(changes: dict[str, Any], problem: str) -> None:
    plan = await adapter(Google()).plan_table(
        TablePlanRequest(node_id=dataset_id(P, DS), definition=_definition(**changes))
    )
    assert plan.statements == [] and any(problem in item.message for item in plan.problems), plan.problems


async def test_an_array_marked_required_is_said_to_be_never_null() -> None:
    columns = [DesignColumn(id="c1", name="tags", type=DesignColumnType(code="text", dimensions=1), not_null=True)]
    plan = await adapter(Google()).plan_table(
        TablePlanRequest(node_id=dataset_id(P, DS), definition=_definition(columns=columns, engine=None))
    )
    assert "NOT NULL" not in plan.statements[0].sql and "never holds as NULL" in plan.warnings[0]
