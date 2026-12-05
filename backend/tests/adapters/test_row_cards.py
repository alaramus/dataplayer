"""A page of rows drawn as cards (D543)."""

import pytest
from pydantic import ValidationError

from app.adapters.fetch import FetchColumn, FetchResult
from app.adapters.relation import ColumnType, TypeCategory
from app.adapters.row_cards import RowCard, RowDeferred, row_cards
from app.adapters.row_commands import RowCommand, RowCommandCondition
from app.adapters.views import (
    BooleanValue,
    CodeValue,
    DeferredRead,
    DocumentView,
    FieldsBlock,
    ListValue,
    MomentValue,
    NumberValue,
    SectionBlock,
    TextValue,
    ViewValue,
)


def _column(name: str, category: TypeCategory = "string") -> FetchColumn:
    return FetchColumn(name=name, type=ColumnType(sql=category, category=category))


def _fields(view: DocumentView) -> dict[str, ViewValue]:
    found: dict[str, ViewValue] = {}
    for block in view.blocks:
        children = block.blocks if isinstance(block, SectionBlock) else [block]
        for child in children:
            if isinstance(child, FieldsBlock):
                found.update({field.label: field.value for field in child.fields})
    return found


ROLES = FetchResult(
    columns=[
        _column("name"),
        _column("superuser", "boolean"),
        _column("can_login", "boolean"),
        _column("connection_limit", "number"),
        _column("valid_until", "datetime"),
    ],
    rows=[
        ["app", "false", "true", "-1", "2027-01-01 00:00:00+00"],
        ["admin", "t", "f", "10", None],
    ],
    has_more=True,
    refresh_seconds=5,
)


def test_values_are_read_by_their_columns_type() -> None:
    page = row_cards(ROLES, None, 0)

    first = _fields(page.items[0])
    # The rules found the title in `name`, as they do in a document (D525).
    assert page.items[0].header.title == "app"
    assert first["Superuser"] == BooleanValue(value=False)
    assert first["Connection limit"] == NumberValue(value=-1)
    moment = first["Valid until"]
    assert isinstance(moment, MomentValue)
    assert moment.value.year == 2027 and moment.value.utcoffset() is not None
    assert page.has_more is True
    assert page.offset == 0
    assert page.refresh_seconds == 5


def test_a_card_lays_out_the_title_flags_and_hidden_columns() -> None:
    card = RowCard(
        title=("name",),
        flags=("superuser", "can_login"),
        flags_name="privileges",
        hidden=("connection_limit",),
    )

    page = row_cards(ROLES, card, 0)

    assert [view.header.title for view in page.items] == ["app", "admin"]
    first, second = (_fields(view) for view in page.items)
    assert first["Privileges"] == ListValue(items=["can login"])
    assert second["Privileges"] == ListValue(items=["superuser"])
    for fields in (first, second):
        assert "Superuser" not in fields
        assert "Connection limit" not in fields
        assert "Name" not in fields


def test_a_title_joins_its_columns_and_a_subtitle_is_the_sources() -> None:
    result = FetchResult(
        columns=[_column("schema"), _column("name"), _column("arguments"), _column("oid", "number")],
        rows=[["demo_lab", "citext_eq", "demo_lab.citext, demo_lab.citext", "16410"]],
        has_more=False,
    )
    card = RowCard(
        title=("schema", "name"),
        subtitle="arguments",
        hidden=("oid",),
        deferred=RowDeferred(title="Definition", columns=("oid",), node_prefix="pg_dataplayer.routines."),
    )

    view = row_cards(result, card, 0).items[0]

    assert view.header.title == "demo_lab.citext_eq"
    assert view.header.subtitle == TextValue(text="demo_lab.citext, demo_lab.citext")
    assert "Oid" not in _fields(view)
    section = view.blocks[-1]
    assert isinstance(section, SectionBlock)
    assert section.title == "Definition"
    assert section.collapsed is True
    assert section.blocks == []
    assert section.deferred == DeferredRead(node_id="pg_dataplayer.routines.16410", representation="sql")


def test_a_row_without_the_deferred_column_has_no_section_to_open() -> None:
    result = FetchResult(columns=[_column("name"), _column("oid")], rows=[["x", None]], has_more=False)
    card = RowCard(deferred=RowDeferred(title="Definition", columns=("oid",), node_prefix="p."))

    view = row_cards(result, card, 0).items[0]

    assert not any(isinstance(block, SectionBlock) and block.deferred for block in view.blocks)


def test_an_untitled_row_is_called_by_its_place_on_the_page() -> None:
    result = FetchResult(columns=[_column("pid", "number")], rows=[["7"], ["8"]], has_more=False)

    page = row_cards(result, None, 40)

    assert [view.header.title for view in page.items] == ["Row 41", "Row 42"]


def test_json_that_does_not_parse_stays_text() -> None:
    result = FetchResult(
        columns=[_column("name"), _column("payload", "json")],
        rows=[["a", "{not json"], ["b", '{"x": 1}']],
        has_more=False,
    )

    first, second = (_fields(view) for view in row_cards(result, None, 0).items)

    assert first["Payload"] == TextValue(text="{not json")
    # An object becomes a section of its own fields.
    assert second["X"] == NumberValue(value=1)


def test_a_deferred_read_names_only_sql() -> None:
    with pytest.raises(ValidationError):
        DeferredRead.model_validate({"node_id": "a", "representation": "table"})


def test_each_card_carries_only_the_values_its_commands_read() -> None:
    install = RowCommand(
        name="install",
        title="Install",
        icon="download",
        description="Install it",
        identified_by="name",
        applies_when=RowCommandCondition(column="installed", equals="false"),
    )
    result = FetchResult(
        columns=[_column("name"), _column("installed", "boolean"), _column("comment")],
        rows=[["citext", "false", "case-insensitive"], ["pgcrypto", "true", None]],
        has_more=False,
    )

    page = row_cards(result, None, 0, [install])

    assert page.row_commands == [install]
    assert page.row_keys == [
        {"name": "citext", "installed": "false"},
        {"name": "pgcrypto", "installed": "true"},
    ]


def test_a_page_without_commands_carries_no_keys() -> None:
    page = row_cards(ROLES, None, 0)

    assert page.row_commands == []
    assert page.row_keys == []


def test_a_flag_kept_as_y_and_n_is_read_as_one() -> None:
    result = FetchResult(
        columns=[_column("user"), _column("locked"), _column("password_expired")],
        rows=[["app", "N", "Y"]],
        has_more=False,
    )
    card = RowCard(title=("user",), flags=("locked", "password_expired"), flags_name="state")

    fields = _fields(row_cards(result, card, 0).items[0])

    assert fields["State"] == ListValue(items=["password expired"])
    assert "Password expired" not in fields


def test_a_statement_column_is_drawn_as_code_after_the_fields() -> None:
    result = FetchResult(
        columns=[_column("name"), _column("table"), _column("definition")],
        rows=[["stamp", "items", "CREATE TRIGGER stamp AFTER INSERT ON items BEGIN SELECT 1; END"], ["empty", "items", None]],
        has_more=False,
    )
    card = RowCard(title=("name",), subtitle="table", code=("definition",))

    first, second = row_cards(result, card, 0).items

    assert _fields(first)["Definition"] == CodeValue(text="CREATE TRIGGER stamp AFTER INSERT ON items BEGIN SELECT 1; END")
    assert "Definition" not in _fields(second)
