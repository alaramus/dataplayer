"""The Spanner console (D531), on the emulator in both dialects."""

import uuid

import pytest

from app.adapters.protocol import AdapterError
from app.adapters.query import (
    ExplainRequest,
    ParameterValue,
    QueryLimits,
    QueryMetadataRequest,
    QueryRequest,
    StatementFinished,
    TransactionContext,
)
from app.adapters.resources import Pooling, ResourceStore
from app.adapters.spanner.adapter import SpannerAdapter
from app.adapters.spanner.explain import plan_tree
from app.adapters.spanner.options import SpannerEmulator
from app.adapters.spanner.statements import positional, prepare, returns_rows
from tests.adapters.spanner_stand import Stand, spanner_stand  # noqa: F401 - the fixture

LIMITS = QueryLimits(
    statement_timeout_seconds=30,
    script_timeout_seconds=60,
    max_statements=50,
    max_statement_bytes=100_000,
    max_result_rows=1000,
    max_result_bytes=1_000_000,
    max_cell_bytes=100_000,
    max_run_results=20,
    max_run_bytes=5_000_000,
    max_messages=100,
)


def _adapter(stand: Stand, database: str | None = None, instance: str | None = None) -> SpannerAdapter:
    return SpannerAdapter(
        SpannerEmulator(
            endpoint=stand.url,
            project=stand.project,
            instance=stand.instance if instance is None else instance,
            database=stand.google if database is None else database,
        ),
        pooling=Pooling(store=ResourceStore(max_entries=4, max_idle_seconds=600), connector_id=uuid.uuid4()),
    )


async def _run(adapter: SpannerAdapter, text: str, mode: str = "auto_commit", **parameters: str | None) -> list[StatementFinished]:
    request = QueryRequest(
        text=text,
        mode=mode,  # type: ignore[arg-type]  # one of ExecutionMode's members
        parameters=[ParameterValue(name=name, value=value) for name, value in parameters.items()],
        limits=LIMITS,
    )
    return [event async for event in adapter.open_query(request).events() if isinstance(event, StatementFinished)]


# --- splitting and classing ------------------------------------------------------


def test_statements_are_split_by_the_dialects_own_rules() -> None:
    script = prepare(
        "SELECT ';' AS a, `x;y` FROM t -- c;\n; # comment;\n"
        "INSERT INTO t (a) VALUES (@a); /* ; */ CREATE FUNCTION f() AS $$ SELECT 1; $$; UPDATE t SET a = '''x;''' WHERE b = @b"
    )
    assert [statement.kind for statement in script.statements] == ["read", "dml", "ddl", "dml"]
    assert script.parameters == ["a", "b"]
    assert script.statements[0].text.startswith("SELECT ';'")
    assert script.statements[2].text.endswith("$$")


def test_transaction_words_and_unknown_statements_are_refused_in_words() -> None:
    script = prepare("BEGIN; COMMIT; CALL cancel_query('1'); SET x = 1")
    assert [statement.kind for statement in script.statements] == ["transaction", "transaction", "unknown", "session"]
    assert all(statement.refused for statement in script.statements)
    assert prepare("DROP TABLE t").statements[0].destructive
    assert prepare("-- only a comment").statements == []


def test_a_postgresql_statement_takes_positional_parameters() -> None:
    assert positional("SELECT * FROM t WHERE a = @a AND b = @b OR a2 = @a AND c = '@a'") == (
        "SELECT * FROM t WHERE a = $1 AND b = $2 OR a2 = $1 AND c = '@a'",
        ["a", "b"],
    )
    assert returns_rows("UPDATE t SET a = 1 WHERE b = 2 THEN RETURN a")
    assert returns_rows("delete from t returning *")
    assert not returns_rows("UPDATE t SET a = 'THEN RETURN'")


def test_a_plan_is_spanners_nodes_as_a_tree() -> None:
    # The first nodes of a join's plan as Spanner answered on 2026-12-01;
    # node 0 comes without its index.
    plan = {
        "planNodes": [
            {
                "kind": "RELATIONAL",
                "displayName": "Distributed Union",
                "childLinks": [{"childIndex": 1}, {"childIndex": 3, "type": "Split Range"}],
                "metadata": {"distribution_table": "Albums"},
            },
            {"index": 1, "kind": "RELATIONAL", "displayName": "Serialize Result", "childLinks": [{"childIndex": 2}]},
            {"index": 2, "kind": "RELATIONAL", "displayName": "Table Scan", "metadata": {"scan_target": "Albums"}},
            {"index": 3, "kind": "SCALAR", "displayName": "Function", "shortRepresentation": {"description": "true"}},
        ]
    }
    tree = plan_tree(plan)
    assert tree.label == "Distributed Union" and tree.details["Split Range"] == "true"
    assert tree.children[0].children[0].label == "Table Scan (Albums)"
    assert tree.children[0].children[0].id == "0.0.0"


# --- runs ----------------------------------------------------------------------------


async def test_a_read_runs_with_a_parameter_typed_by_spanner(spanner_stand: Stand) -> None:  # noqa: F811
    adapter = _adapter(spanner_stand)
    profile = adapter.query_profile()
    assert profile.parameter_syntax == "named_at" and "manual" in profile.statement_modes
    finished = await _run(adapter, "SELECT SingerId, LastName FROM Singers WHERE SingerId >= @id ORDER BY SingerId", "read", id="2")
    assert finished[0].status == "succeeded"
    assert finished[0].result is not None and finished[0].result.rows == [["2", "Kim"], ["3", "Int"]]
    missing = await _run(adapter, "SELECT @nope AS x", "read")
    assert missing[0].status == "failed" and "@nope" in (missing[0].diagnostic.message if missing[0].diagnostic else "")


async def test_a_read_refuses_a_change(spanner_stand: Stand) -> None:  # noqa: F811
    adapter = _adapter(spanner_stand)
    finished = await _run(adapter, "DELETE FROM shop.Items WHERE TRUE", "read")
    assert finished[0].status == "failed" and finished[0].diagnostic is not None
    assert finished[0].diagnostic.category == "read_only"


async def test_auto_commit_is_one_transaction_all_or_nothing(spanner_stand: Stand) -> None:  # noqa: F811
    adapter = _adapter(spanner_stand)
    finished = await _run(
        adapter,
        "INSERT INTO shop.Items (Id, Name) VALUES (100, 'kept'); "
        "SELECT Name FROM shop.Items WHERE Id = 100; "
        "UPDATE shop.Items SET Name = 'renamed' WHERE Id = 100 THEN RETURN Id, Name",
    )
    assert [one.status for one in finished] == ["succeeded"] * 3
    assert finished[0].affected_rows == 1
    assert finished[1].result is not None and finished[1].result.rows == [["kept"]]
    assert finished[2].result is not None and finished[2].result.rows == [["100", "renamed"]]
    failed = await _run(
        adapter,
        "INSERT INTO shop.Items (Id, Name) VALUES (101, 'undone'); INSERT INTO shop.Items (Id, Name) VALUES (100, 'twice')",
    )
    assert [one.status for one in failed] == ["succeeded", "failed"]
    after = await _run(adapter, "SELECT Id FROM shop.Items WHERE Id >= 100 ORDER BY Id", "read")
    assert after[0].result is not None and after[0].result.rows == [["100"]]
    await _run(adapter, "DELETE FROM shop.Items WHERE Id >= 100")


async def test_structure_changes_run_as_one_batch_and_alone(spanner_stand: Stand) -> None:  # noqa: F811
    adapter = _adapter(spanner_stand)
    finished = await _run(
        adapter,
        "CREATE TABLE Console1 (Id INT64 NOT NULL, Note STRING(MAX)) PRIMARY KEY (Id); "
        "CREATE INDEX Console1ById ON Console1 (Id DESC)",
    )
    assert [one.status for one in finished] == ["succeeded", "succeeded"]
    assert finished[0].effect is not None and finished[0].effect.reload_node_ids
    assert (await _run(adapter, "INSERT INTO Console1 (Id) VALUES (1)"))[0].status == "succeeded"
    # Spanner checks a batch first and refuses it whole when a statement
    # names what is not there (checked): nothing is applied.
    refused = await _run(adapter, "DROP INDEX Console1ById; DROP TABLE Nope")
    assert [one.status for one in refused] == ["failed", "not_run"]
    # A statement that fails as it is applied stops the batch there, the ones
    # before it kept: a NULL refuses NOT NULL.
    stopped = await _run(
        adapter,
        "DROP INDEX Console1ById; ALTER TABLE Console1 ALTER COLUMN Note STRING(MAX) NOT NULL; DROP TABLE Console1",
    )
    assert [one.status for one in stopped] == ["succeeded", "failed", "not_run"]
    mixed = await _run(adapter, "DROP TABLE Console1; DELETE FROM shop.Items WHERE TRUE")
    assert mixed[0].status == "failed" and mixed[0].diagnostic is not None
    assert "structure" in mixed[0].diagnostic.message
    assert (await _run(adapter, "DROP TABLE Console1"))[0].status == "succeeded"


async def test_a_held_transaction_waits_for_commit_or_rollback(spanner_stand: Stand) -> None:  # noqa: F811
    adapter = _adapter(spanner_stand)
    held = await adapter.begin_transaction(TransactionContext())
    run = held.execute(
        QueryRequest(text="INSERT INTO shop.Items (Id, Name) VALUES (200, 'held')", mode="manual", limits=LIMITS)
    )
    events = [event async for event in run.events()]
    held.absorb(run)
    assert held.state().mutating_statements == 1 and held.state().affected_rows == 1
    unseen = await _run(adapter, "SELECT Id FROM shop.Items WHERE Id = 200", "read")
    assert unseen[0].result is not None and unseen[0].result.rows == []
    await held.rollback()
    assert not held.state().open and events
    held = await adapter.begin_transaction(TransactionContext())
    run = held.execute(
        QueryRequest(text="INSERT INTO shop.Items (Id, Name) VALUES (201, 'held')", mode="manual", limits=LIMITS)
    )
    _ = [event async for event in run.events()]
    held.absorb(run)
    await held.commit()
    seen = await _run(adapter, "SELECT Id FROM shop.Items WHERE Id >= 200", "read")
    assert seen[0].result is not None and seen[0].result.rows == [["201"]]
    await _run(adapter, "DELETE FROM shop.Items WHERE Id >= 200")


async def test_a_rehearsal_counts_rows_and_keeps_nothing(spanner_stand: Stand) -> None:  # noqa: F811
    adapter = _adapter(spanner_stand)
    rehearsal = await adapter.rehearse_query(
        QueryRequest(text="DELETE FROM shop.Items WHERE Id > 0", mode="auto_commit", limits=LIMITS)
    )
    assert rehearsal.runnable and rehearsal.statements[0].affected_rows == 2
    left = await _run(adapter, "SELECT COUNT(*) FROM shop.Items", "read")
    assert left[0].result is not None and left[0].result.rows == [["2"]]


async def test_explain_is_spanners_plan_as_a_tree(spanner_stand: Stand) -> None:  # noqa: F811
    adapter = _adapter(spanner_stand)
    explained = await adapter.explain_query(
        ExplainRequest(text="SELECT s.FirstName, a.Title FROM Singers s JOIN Albums a ON a.SingerId = s.SingerId")
    )
    # The emulator plans nothing; it answers with one node saying so (checked).
    assert explained.plan.id == "0" and explained.raw
    with pytest.raises(ValueError):
        await adapter.explain_query(ExplainRequest(text="SELECT 1; SELECT 2"))


async def test_the_editor_is_told_the_databases_relations_and_columns(spanner_stand: Stand) -> None:  # noqa: F811
    adapter = _adapter(spanner_stand)
    metadata = await adapter.query_metadata(QueryMetadataRequest(relations=["Singers", "shop.Items"]))
    assert metadata.schemas == ["shop"]
    assert {(one.schema_name, one.name) for one in metadata.relations} >= {("", "Singers"), ("shop", "Items")}
    assert [one.name for one in metadata.columns["shop.Items"]] == ["Id", "Name"]


async def test_a_postgresql_database_runs_its_own_dialect(spanner_stand: Stand) -> None:  # noqa: F811
    adapter = _adapter(spanner_stand, database=spanner_stand.postgres)
    finished = await _run(adapter, "SELECT singer_id, last_name FROM singers WHERE singer_id = @id", "read", id="2")
    assert finished[0].result is not None and finished[0].result.rows == [["2", "Kim"]]
    returned = await _run(adapter, "UPDATE shop.items SET name = 'uno' WHERE id = 1 RETURNING name")
    assert returned[0].result is not None and returned[0].result.rows == [["uno"]]


async def test_the_console_needs_its_database_named_where_there_are_several(spanner_stand: Stand) -> None:  # noqa: F811
    adapter = _adapter(spanner_stand, database="", instance="")
    request = QueryRequest(text="SELECT 1", mode="read", limits=LIMITS)
    with pytest.raises(AdapterError, match="Name the database"):
        _ = [event async for event in adapter.open_query(request).events()]
    absent = _adapter(spanner_stand, database="nope_db")
    with pytest.raises(AdapterError, match="not there"):
        _ = [event async for event in absent.open_query(request).events()]
