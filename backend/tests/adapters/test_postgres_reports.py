"""The reports a PostgreSQL connection publishes about itself (D55)."""

import pytest

from app.adapters.catalog import ReportNode
from app.adapters.content import ContentRequest, SqlContent
from app.adapters.fetch import FetchRequest, ScalarFilter, Sort
from app.adapters.postgres.adapter import PostgresAdapter
from app.adapters.postgres.options import PostgresUserPassword
from app.adapters.postgres.system_reports import (
    REPORTS,
    ROUTINE_PREFIX,
    SECTION_ID,
    SystemReport,
    routine_oid,
)
from app.adapters.protocol import NodeNotFound
from tests.utils.database import working_postgres_options


def _adapter() -> PostgresAdapter:
    return PostgresAdapter(PostgresUserPassword(**working_postgres_options()))


async def test_the_root_offers_the_section_beside_the_schemas() -> None:
    nodes = await _adapter().list_children(None)

    section = next(node for node in nodes if node.id == SECTION_ID)
    assert isinstance(section, ReportNode)
    assert section.has_children is True
    assert section.representations == []
    assert section.description is not None
    # Beside the schemas, not instead of them.
    assert any(node.kind == "schema" for node in nodes)


async def test_the_section_lists_every_registered_report() -> None:
    nodes = await _adapter().list_children(SECTION_ID)

    assert [node.id for node in nodes] == [report.node_id for report in REPORTS]
    for node in nodes:
        assert isinstance(node, ReportNode)
        assert node.has_children is False
        # A table of what the server says, its rows as cards where the report
        # lays them out (D543), and the statement that asked it: a report
        # answers for its own SQL, which is how somebody checks what they are
        # reading.
        assert [item.kind for item in node.representations][-1] == "sql"
        # A report is not a relation and answers no relation model.
        assert node.describable is False


async def test_a_report_says_where_it_lives() -> None:
    path = await _adapter().path_to(REPORTS[0].node_id)

    assert [node.id for node in path] == [SECTION_ID, REPORTS[0].node_id]


async def test_an_id_in_the_section_naming_no_report_is_gone() -> None:
    with pytest.raises(NodeNotFound):
        await _adapter().path_to(f"{SECTION_ID}.not_a_report")


@pytest.mark.parametrize("report", REPORTS, ids=lambda report: report.key)
async def test_every_report_reads(report: SystemReport) -> None:
    """Each statement runs, describes its columns and returns rows.

    Parameterised over the registry rather than written out, so a report added
    without a working statement fails here rather than when someone opens it.
    """
    result = await _adapter().fetch(FetchRequest(node_id=report.node_id, limit=5))

    assert result.columns
    assert result.rows
    assert all(len(row) == len(result.columns) for row in result.rows)


async def test_a_report_is_read_only_and_names_no_row() -> None:
    result = await _adapter().fetch(
        FetchRequest(node_id=f"{SECTION_ID}.settings", limit=5)
    )

    assert result.update_supported is False
    assert result.insert_supported is False
    assert result.delete_supported is False
    assert all(handle is None for handle in result.row_handles)
    assert not any(column.editable for column in result.columns)
    assert result.references == []
    # Nor read downwards: the row view is the relation model and the ways in
    # and out of a row, and a report has neither (D111).
    assert result.record_supported is False
    assert result.record_reason is not None


async def test_an_ordinary_relation_still_opens_a_row_downwards() -> None:
    """The withdrawal belongs to the report, not to the source."""
    result = await _adapter().fetch(FetchRequest(node_id="public.connector", limit=1))

    assert result.record_supported is True
    assert result.record_reason is None


async def test_a_report_pages_sorts_and_filters_like_a_relation() -> None:
    """pg_settings always holds hundreds of rows, so this is not vacuous."""
    adapter = _adapter()
    node_id = f"{SECTION_ID}.settings"

    first = await adapter.fetch(
        FetchRequest(node_id=node_id, limit=5, sort=[Sort(column="name")])
    )
    second = await adapter.fetch(
        FetchRequest(node_id=node_id, limit=5, offset=5, sort=[Sort(column="name")])
    )
    descending = await adapter.fetch(
        FetchRequest(
            node_id=node_id, limit=5, sort=[Sort(column="name", descending=True)]
        )
    )

    assert first.has_more is True
    assert first.rows != second.rows
    assert first.rows != descending.rows

    name_at = [column.name for column in first.columns].index("name")
    filtered = await adapter.fetch(
        FetchRequest(
            node_id=node_id,
            limit=5,
            filters=[ScalarFilter(column="name", op="eq", value="max_connections")],
        )
    )
    assert [row[name_at] for row in filtered.rows] == ["max_connections"]


async def test_a_report_computes_what_no_relation_holds() -> None:
    """The three that are a query rather than a relation are why D55 exists."""
    result = await _adapter().fetch(
        FetchRequest(node_id=f"{SECTION_ID}.tablespaces", limit=10)
    )

    names = [column.name for column in result.columns]
    assert "size_bytes" in names
    assert "objects" in names
    values = {row[names.index("name")] for row in result.rows}
    assert "pg_default" in values


async def test_a_column_a_report_does_not_have_is_refused() -> None:
    """The identifier is checked against what the server described."""
    with pytest.raises(ValueError, match="nonsense"):
        await _adapter().fetch(
            FetchRequest(
                node_id=f"{SECTION_ID}.roles",
                limit=5,
                sort=[Sort(column="nonsense")],
            )
        )


async def test_a_report_id_naming_no_report_is_not_read_as_a_relation() -> None:
    with pytest.raises(ValueError, match="report"):
        await _adapter().fetch(FetchRequest(node_id=f"{SECTION_ID}.nope", limit=5))


async def test_some_reports_open_as_cards_and_the_rest_as_tables() -> None:
    nodes = await _adapter().list_children(SECTION_ID)

    opens = {node.id.removeprefix(f"{SECTION_ID}."): node.representations[0].kind for node in nodes}
    assert opens == {
        "processes": "table",
        "settings": "table",
        "tablespaces": "row_cards",
        "roles": "row_cards",
        "routines": "row_cards",
        "extensions": "table",
    }
    # Each offers the other way of reading it, second.
    assert all(
        {item.kind for item in node.representations[:2]} == {"table", "row_cards"} for node in nodes
    )


# Built-in routines, whose oids PostgreSQL fixes in its own catalog: lower(text)
# and the aggregate count(*). A definition is read by oid whatever the schema.
LOWER_TEXT = 870
COUNT_STAR = 2803


async def test_a_routines_definition_is_read_by_its_oid() -> None:
    content = await _adapter().read_content(
        ContentRequest(node_id=f"{ROUTINE_PREFIX}{LOWER_TEXT}", representation="sql")
    )

    assert isinstance(content, SqlContent)
    assert content.text.startswith("CREATE OR REPLACE FUNCTION pg_catalog.lower(text)")
    assert content.truncated is False


async def test_an_aggregate_says_it_has_no_definition() -> None:
    content = await _adapter().read_content(
        ContentRequest(node_id=f"{ROUTINE_PREFIX}{COUNT_STAR}", representation="sql")
    )

    assert isinstance(content, SqlContent)
    assert content.text == ""
    assert content.notice is not None


async def test_a_routine_that_is_not_there_is_gone() -> None:
    with pytest.raises(NodeNotFound):
        await _adapter().read_content(
            ContentRequest(node_id=f"{ROUTINE_PREFIX}4294967295", representation="sql")
        )


@pytest.mark.parametrize(
    "node_id",
    [
        ROUTINE_PREFIX,
        f"{ROUTINE_PREFIX}1;drop",
        f"{ROUTINE_PREFIX}²",
        f"{ROUTINE_PREFIX}99999999999",
        f"{SECTION_ID}.routines",
    ],
)
def test_only_a_number_names_a_routine(node_id: str) -> None:
    assert routine_oid(node_id) is None


def test_a_number_names_a_routine() -> None:
    assert routine_oid(f"{ROUTINE_PREFIX}16410") == 16410
