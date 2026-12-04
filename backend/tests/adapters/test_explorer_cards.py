"""A JSON file's records read as cards (D535)."""

import json
from pathlib import Path
from typing import Any

import pytest

from app.adapters.content import CardsContent, ContentRequest
from app.adapters.explorer.content import MAX_JSON_BYTES, ExplorerContent
from app.adapters.explorer.formats import representations_of
from app.adapters.file.storage import LocalStorage
from app.adapters.views import (
    DocumentView,
    FieldsBlock,
    MomentValue,
    SectionBlock,
    ViewValue,
)


@pytest.fixture
def content(tmp_path: Path) -> ExplorerContent:
    return ExplorerContent(LocalStorage(tmp_path))


def _write(root: Path, name: str, value: Any) -> None:
    (root / name).write_text(value if isinstance(value, str) else json.dumps(value), encoding="utf-8", newline="\n")


async def _cards(content: ExplorerContent, name: str, *, limit: int = 50, offset: int = 0) -> CardsContent:
    result = await content.read_content(
        ContentRequest(node_id=name, representation="cards", limit=limit, offset=offset)
    )
    assert isinstance(result, CardsContent)
    return result


def _fields(view: DocumentView) -> dict[str, ViewValue]:
    found: dict[str, ViewValue] = {}
    for block in view.blocks:
        children = block.blocks if isinstance(block, SectionBlock) else [block]
        for child in children:
            if isinstance(child, FieldsBlock):
                found.update({field.label: field.value for field in child.fields})
    return found


def _titles(result: CardsContent) -> list[str]:
    return [view.header.title for view in result.items]


def test_json_and_json_lines_offer_cards_between_their_text_and_table() -> None:
    assert [item.kind for item in representations_of("people.json")] == ["json", "cards", "table"]
    assert [item.kind for item in representations_of("events.JSONL")] == ["jsonl", "cards", "table"]
    assert [item.kind for item in representations_of("events.ndjson")] == ["jsonl", "cards", "table"]
    assert "cards" not in {item.kind for item in representations_of("people.csv")}


async def test_an_array_of_objects_is_a_card_each(content: ExplorerContent, tmp_path: Path) -> None:
    _write(tmp_path, "people.json", [{"name": "Ada", "age": 36}, {"name": "Alan", "age": 41}])

    result = await _cards(content, "people.json")

    assert result.refusal is None
    assert _titles(result) == ["Ada", "Alan"]
    assert result.total == 2
    assert result.found_in is None
    assert not result.has_more


async def test_json_lines_are_a_card_a_line(content: ExplorerContent, tmp_path: Path) -> None:
    _write(tmp_path, "events.jsonl", '{"name": "start"}\n\n{"name": "stop"}\n')

    result = await _cards(content, "events.jsonl")

    assert result.refusal is None
    assert _titles(result) == ["start", "stop"]


async def test_the_one_array_of_objects_in_an_object_is_the_cards(
    content: ExplorerContent, tmp_path: Path
) -> None:
    _write(tmp_path, "page.json", {"page": 1, "tags": ["a", "b"], "items": [{"name": "one"}, {"name": "two"}]})

    result = await _cards(content, "page.json")

    assert result.refusal is None
    assert _titles(result) == ["one", "two"]
    assert result.found_in == "items"


async def test_a_single_object_is_one_card(content: ExplorerContent, tmp_path: Path) -> None:
    _write(tmp_path, "settings.json", {"name": "Main", "port": 8080, "tags": ["a"]})

    result = await _cards(content, "settings.json")

    assert result.refusal is None
    assert _titles(result) == ["Main"]
    assert result.total == 1


async def test_a_card_without_a_title_is_called_by_its_place(content: ExplorerContent, tmp_path: Path) -> None:
    _write(tmp_path, "points.json", [{"x": 1}, {"x": 2}])
    _write(tmp_path, "points.jsonl", '{"x": 1}\n\n{"x": 2}\n')

    assert _titles(await _cards(content, "points.json", offset=1)) == ["Record 2"]
    assert _titles(await _cards(content, "points.jsonl")) == ["Line 1", "Line 3"]


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("42", "a single value"),
        ('"text"', "a single value"),
        ("[1, 2, 3]", "values, not objects"),
        ('[{"a": 1}, 2]', "item 2 is not an object"),
        ('{"left": [{"a": 1}], "right": [{"b": 2}]}', "several arrays of objects (left, right)"),
        ('{"a": 1', "not valid JSON"),
        ('{"a": NaN}', "not valid JSON"),
    ],
)
async def test_a_shape_that_is_not_records_is_refused_with_its_reason(
    content: ExplorerContent, tmp_path: Path, text: str, reason: str
) -> None:
    _write(tmp_path, "odd.json", text)

    result = await _cards(content, "odd.json")

    assert result.items == []
    assert result.refusal is not None
    assert reason in result.refusal


async def test_a_file_past_the_whole_document_ceiling_is_refused(
    content: ExplorerContent, tmp_path: Path
) -> None:
    (tmp_path / "huge.json").write_bytes(b"[" + b" " * MAX_JSON_BYTES + b"]")

    result = await _cards(content, "huge.json")

    assert result.items == []
    assert result.refusal is not None
    assert "larger than 4 MB" in result.refusal


async def test_a_file_that_is_not_utf8_is_refused(content: ExplorerContent, tmp_path: Path) -> None:
    (tmp_path / "latin.json").write_bytes(b'{"name": "caf\xe9"}')

    result = await _cards(content, "latin.json")

    assert result.refusal is not None
    assert "UTF-8" in result.refusal


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ('{"a": 1}\n[1]\n', "Line 2 is not an object"),
        ('{"a": 1}\nnot json\n', "Line 2 is not valid JSON"),
    ],
)
async def test_a_json_lines_page_with_a_line_that_is_not_an_object_is_refused(
    content: ExplorerContent, tmp_path: Path, text: str, reason: str
) -> None:
    _write(tmp_path, "events.jsonl", text)

    result = await _cards(content, "events.jsonl")

    assert result.items == []
    assert result.refusal is not None
    assert reason in result.refusal


async def test_dollar_keys_in_plain_json_are_fields_not_mongodb_types(
    content: ExplorerContent, tmp_path: Path
) -> None:
    _write(
        tmp_path,
        "export.json",
        [{"name": "one", "created": {"$date": "2024-01-02T03:04:05Z"}, "ref": {"$oid": "573a1390f29313caabcd42e8"}}],
    )

    result = await _cards(content, "export.json")

    (view,) = result.items
    fields = _fields(view)
    # Under Extended JSON these would be one moment and one identifier; here
    # each is an object holding a key that happens to start with a dollar.
    assert "created" not in fields
    assert "ref" not in fields
    sections = [block.title for block in view.blocks if isinstance(block, SectionBlock)]
    assert "Created" in sections and "Ref" in sections
    dated = next(value for name, value in fields.items() if "date" in name.lower())
    # The text itself is still read as the moment it plainly is.
    assert isinstance(dated, MomentValue)


async def test_a_large_array_is_read_in_pages_planned_one_page_at_a_time(
    content: ExplorerContent, tmp_path: Path
) -> None:
    # The first page names nothing a title could be; the third holds names.
    records = [{"n": index} for index in range(100)] + [{"n": index, "name": f"r{index}"} for index in range(100, 250)]
    _write(tmp_path, "many.json", records)

    first = await _cards(content, "many.json", limit=100, offset=0)
    third = await _cards(content, "many.json", limit=100, offset=200)

    assert first.total == third.total == 250
    assert len(first.items) == 100 and first.has_more
    assert first.items[0].header.title == "Record 1"
    assert len(third.items) == 50 and not third.has_more
    assert third.offset == 200
    assert _titles(third)[:2] == ["r200", "r201"]


async def test_json_lines_page_by_records(content: ExplorerContent, tmp_path: Path) -> None:
    _write(tmp_path, "many.jsonl", "".join(f'{{"name": "e{index}"}}\n' for index in range(120)))

    first = await _cards(content, "many.jsonl", limit=100)
    second = await _cards(content, "many.jsonl", limit=100, offset=100)

    assert len(first.items) == 100 and first.has_more
    assert _titles(second)[0] == "e100" and len(second.items) == 20 and not second.has_more


async def test_an_empty_array_is_no_cards_rather_than_a_refusal(
    content: ExplorerContent, tmp_path: Path
) -> None:
    _write(tmp_path, "empty.json", [])

    result = await _cards(content, "empty.json")

    assert result.refusal is None
    assert result.items == [] and result.total == 0


async def test_a_file_that_does_not_offer_cards_is_refused_as_any_representation(
    content: ExplorerContent, tmp_path: Path
) -> None:
    _write(tmp_path, "people.csv", "name\nAda\n")

    with pytest.raises(ValueError, match="cards"):
        await _cards(content, "people.csv")
