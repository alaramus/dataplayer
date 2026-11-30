"""PartiQL run on DynamoDB Local through the console's protocol (D516)."""

from typing import Any

import pytest

from app.adapters.dynamodb.adapter import DynamodbAdapter
from app.adapters.dynamodb.query import prepare
from app.adapters.query import (
    GenerateQueryRequest,
    QueryLimits,
    QueryRequest,
    StatementFinished,
)
from tests.adapters.dynamodb_stand import Stand

LIMITS = QueryLimits(
    statement_timeout_seconds=30,
    script_timeout_seconds=60,
    max_statements=20,
    max_statement_bytes=100_000,
    max_result_rows=1000,
    max_result_bytes=10_000_000,
    max_cell_bytes=1_000_000,
    max_run_results=10,
    max_run_bytes=20_000_000,
    max_messages=100,
)


async def _run(adapter: DynamodbAdapter, text: str, mode: Any = "auto_commit") -> list[StatementFinished]:
    execution = adapter.open_query(QueryRequest(text=text, mode=mode, limits=LIMITS))
    return [event async for event in execution.events() if isinstance(event, StatementFinished)]


def test_statements_are_split_and_classed_by_their_first_word() -> None:
    script = prepare("SELECT * FROM \"t\" WHERE a = 'x;y';\n-- a note\nDELETE FROM \"t\" WHERE a = 'x'; CREATE TABLE x")
    assert [(one.kind, one.destructive) for one in script.statements] == [
        ("read", False),
        ("dml", True),
        ("unknown", False),
    ]
    assert script.statements[0].text == "SELECT * FROM \"t\" WHERE a = 'x;y'"
    assert script.statements[2].refused is not None
    assert prepare("SELECT * FROM t WHERE a = ?").statements[0].refused is not None
    assert prepare("SELECT * FROM t WHERE a = '?'").statements[0].refused is None


async def test_a_select_reads_items_as_a_result(stand: Stand, local: DynamodbAdapter) -> None:
    orders = stand.orders()
    [finished] = await _run(local, f"SELECT customer, placed, tags FROM \"{orders}\" WHERE customer = 'c0'", "read")  # noqa: S608 - PartiQL the test writes, as a person would
    assert finished.status == "succeeded" and finished.result is not None
    assert {column.name for column in finished.result.columns} == {"customer", "placed", "tags"}
    assert len(finished.result.rows) == 9
    assert finished.notices and "capacity units" in finished.notices[0].message


async def test_a_write_runs_alone_and_is_kept(stand: Stand, local: DynamodbAdapter) -> None:
    table = stand.plain()
    [done] = await _run(local, f"INSERT INTO \"{table}\" VALUE {{'id': 'a', 'n': 1}}")  # noqa: S608 - PartiQL the test writes, as a person would
    assert done.status == "succeeded" and done.command_tag == "INSERT"
    [read] = await _run(local, f"SELECT * FROM \"{table}\"", "read")  # noqa: S608 - PartiQL the test writes, as a person would
    assert read.result is not None
    assert [sorted(cell or "" for cell in row) for row in read.result.rows] == [["1", "a"]]
    together = await _run(local, f"SELECT * FROM \"{table}\"; DELETE FROM \"{table}\" WHERE id = 'a'")  # noqa: S608 - PartiQL the test writes, as a person would
    assert together[1].status == "failed" and together[1].diagnostic is not None
    refused = await _run(local, f"DELETE FROM \"{table}\" WHERE id = 'a'", "read")  # noqa: S608 - PartiQL the test writes, as a person would
    assert refused[0].status == "failed"


async def test_a_malformed_statement_is_told_in_dynamodb_s_words(stand: Stand, local: DynamodbAdapter) -> None:
    table = stand.plain()
    [failed] = await _run(local, f"SELECT FROM \"{table}\" WHERE", "read")  # noqa: S608 - PartiQL the test writes, as a person would
    assert failed.status == "failed" and failed.diagnostic is not None
    assert "arn:aws" not in failed.diagnostic.message and failed.diagnostic.message


async def test_a_table_opens_as_a_scan_said_in_a_comment(stand: Stand, local: DynamodbAdapter) -> None:
    orders = stand.orders()
    select = await local.generate_query(GenerateQueryRequest(node_id=orders))
    comment, statement = select.text.split("\n")
    assert comment.startswith("-- ") and "customer" in comment and "Scan" in comment
    assert statement == f'SELECT * FROM "{orders}"'  # noqa: S608 - the expected text, not a query built
    assert (await local.generate_query(GenerateQueryRequest(node_id=orders, kind="name"))).text == f'"{orders}"'
    columns = (await local.generate_query(GenerateQueryRequest(node_id=orders, kind="columns"))).text
    assert columns.startswith('"customer", "placed"')
    [finished] = await _run(local, select.text, "read")
    assert finished.status == "succeeded" and finished.row_count == 25


async def test_a_report_is_not_opened_as_a_query(local: DynamodbAdapter) -> None:
    with pytest.raises(ValueError):
        await local.generate_query(GenerateQueryRequest(node_id="\\region\\tables"))
