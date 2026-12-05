"""A report of names and values drawn as one card (D543)."""

from app.adapters.fetch import FetchColumn, FetchResult
from app.adapters.relation import ColumnType
from app.adapters.representations import NodeRepresentation
from app.adapters.row_cards import (
    SheetCard,
    SheetGroup,
    SheetState,
    laid_out,
    table_and_cards,
)
from app.adapters.sheet_cards import sheet_card
from app.adapters.views import (
    BooleanValue,
    BytesValue,
    DocumentView,
    DurationValue,
    EmptyValue,
    FieldsBlock,
    ListValue,
    MomentValue,
    NoticeBlock,
    NumberValue,
    SectionBlock,
    StateValue,
    TextValue,
    ViewValue,
)

_TEXT = ColumnType(sql="text", category="string")


def _pairs(*rows: tuple[str, str | None], has_more: bool = False) -> FetchResult:
    return FetchResult(
        columns=[FetchColumn(name="name", type=_TEXT), FetchColumn(name="value", type=_TEXT)],
        rows=[list(row) for row in rows],
        has_more=has_more,
        refresh_seconds=10,
    )


def _fields(view: DocumentView) -> dict[str, ViewValue]:
    found: dict[str, ViewValue] = {}
    for block in view.blocks:
        children = block.blocks if isinstance(block, SectionBlock) else [block]
        for child in children:
            if isinstance(child, FieldsBlock):
                found.update({field.label: field.value for field in child.fields})
    return found


def test_the_whole_report_is_one_card_with_nothing_to_page() -> None:
    page = sheet_card(_pairs(("encoding", "UTF-8"), ("page_count", "12")), SheetCard(title="File"))

    assert page.single is True
    assert page.has_more is False
    assert page.refresh_seconds == 10
    (view,) = page.items
    assert view.header.title == "File"
    assert _fields(view) == {"Encoding": TextValue(text="UTF-8"), "Page count": NumberValue(value=12)}


def test_values_are_read_as_what_they_are() -> None:
    result = _pairs(
        ("size_bytes", "4096"),
        ("Rootless", "false"),
        ("SystemTime", "2026-12-05T10:00:00Z"),
        ("SecurityOptions", '["name=seccomp", "name=cgroupns"]'),
        ("tcp_port", "6379"),
        ("ApiVersion", "1.47"),
        ("uptime_in_seconds", "90"),
        ("maxmemory", "—"),
    )
    card = SheetCard(title="Server", kinds=(("uptime_in_seconds", "seconds"),))

    fields = _fields(sheet_card(result, card).items[0])

    assert fields["Size bytes"] == BytesValue(value=4096)
    assert fields["Rootless"] == BooleanValue(value=False)
    assert isinstance(fields["System time"], MomentValue)
    assert fields["Security options"] == ListValue(items=["name=seccomp", "name=cgroupns"])
    # A port and a version are labels, not counts with a thousands separator.
    assert fields["Tcp port"] == TextValue(text="6379")
    assert fields["Api version"] == TextValue(text="1.47")
    assert fields["Uptime in seconds"] == DurationValue(seconds=90)
    assert fields["Maxmemory"] == EmptyValue()


def test_a_card_is_titled_grouped_and_toned_as_laid_out() -> None:
    result = _pairs(
        ("Cluster id", "abc"),
        ("Release", "4.1"),
        ("Partitions without a leader", "2"),
        ("Partitions short of replicas", "0"),
        ("Queues", "7"),
        ("Odd one", "x"),
    )
    card = SheetCard(
        title="Cluster",
        title_from="Cluster id",
        subtitle_from="Release",
        groups=(SheetGroup("Health", ("Partitions without a leader", "Partitions short of replicas")), SheetGroup("Objects", ("Queues",))),
        states=(
            SheetState("Partitions without a leader", good=("0",), otherwise="bad", heads=True),
            SheetState("Partitions short of replicas", good=("0",)),
        ),
    )

    view = sheet_card(result, card).items[0]

    assert view.header.title == "abc"
    assert view.header.subtitle == TextValue(text="4.1")
    assert view.header.state == StateValue(word="2", tone="bad")
    sections = [block for block in view.blocks if isinstance(block, SectionBlock)]
    assert [section.title for section in sections] == ["Health", "Objects", "Other"]
    fields = _fields(view)
    assert fields["Partitions short of replicas"] == StateValue(word="0", tone="good")
    assert "Cluster id" not in fields and "Release" not in fields
    assert fields["Odd one"] == TextValue(text="x")


def test_a_dotted_name_in_a_group_is_labelled_by_its_last_part() -> None:
    result = _pairs(("server.redis_version", "7.4"), ("server.os", "Linux"))
    card = SheetCard(title="Server", groups=(SheetGroup("Server", ("server.os",)),))

    assert "Os" in _fields(sheet_card(result, card).items[0])


def test_a_report_of_one_column_is_a_list_and_one_state() -> None:
    result = FetchResult(columns=[FetchColumn(name="finding", type=_TEXT)], rows=[["ok"]], has_more=False)
    card = SheetCard(title="Integrity", states=(SheetState("finding", good=("ok",), otherwise="bad", heads=True),))

    view = sheet_card(result, card).items[0]

    assert view.header.state == StateValue(word="ok", tone="good")
    assert _fields(view)["Values"] == ListValue(items=["ok"])

    damaged = FetchResult(columns=result.columns, rows=[["ok"], ["page 3 is damaged"]], has_more=False)
    assert sheet_card(damaged, card).items[0].header.state == StateValue(word="page 3 is damaged", tone="bad")


def test_a_report_longer_than_a_read_says_the_table_holds_the_rest() -> None:
    view = sheet_card(_pairs(("a", "1"), has_more=True), SheetCard(title="Variables")).items[0]

    assert isinstance(view.blocks[-1], NoticeBlock)


def test_a_report_with_no_rows_has_no_card() -> None:
    page = sheet_card(_pairs(), SheetCard(title="Alarms"))

    assert page.items == []
    assert page.single is True


def test_a_sheet_takes_its_report_s_title_and_its_place_among_representations() -> None:
    table = NodeRepresentation(kind="table", title="View as table")

    assert laid_out(SheetCard(), "Engine") == SheetCard(title="Engine")
    assert laid_out(SheetCard(title="Kept"), "Engine") == SheetCard(title="Kept")
    assert [one.kind for one in table_and_cards(table, SheetCard(opens=True))] == ["row_cards", "table"]
    assert [one.kind for one in table_and_cards(table, SheetCard())] == ["table", "row_cards"]
