"""A page of documents drawn as cards by rules (D525, D526)."""

import base64
import json
import struct
from typing import Any

from app.adapters import jsontext
from app.adapters.content import json_tree
from app.adapters.document_cards import cards, label, readable
from app.adapters.documents import DocumentItem, Notation
from app.adapters.views import (
    MAX_BLOCKS,
    DocumentView,
    FieldsBlock,
    NoticeBlock,
    PairsBlock,
    SectionBlock,
    TableBlock,
    ViewValue,
)


def _item(document: Any, *, title: str | None = None) -> DocumentItem:
    text = json.dumps(document)
    return DocumentItem(text=text, value=json_tree(jsontext.load(text)), title=title)


def _views(*documents: Any, notation: Notation = "extended_json") -> list[DocumentView]:
    drawn = cards([_item(document) for document in documents], notation)
    views = [item.view for item in drawn]
    assert all(view is not None for view in views)
    return [view for view in views if view is not None]


def _fields(view: DocumentView) -> dict[str, ViewValue]:
    """Every field of the card by its label, sections' included."""
    found: dict[str, ViewValue] = {}
    for block in view.blocks:
        children = block.blocks if isinstance(block, SectionBlock) else [block]
        for child in children:
            if isinstance(child, FieldsBlock):
                found.update({field.label: field.value for field in child.fields})
    return found


def _section(view: DocumentView, title: str) -> SectionBlock:
    return next(block for block in view.blocks if isinstance(block, SectionBlock) and block.title == title)


def _vector(element: int, values: list[float]) -> str:
    body = struct.pack(f"<{len(values)}f", *values) if element == 0x27 else bytes(int(v) for v in values)
    return base64.b64encode(bytes([element, 0]) + body).decode()


FILM = {
    "_id": {"$oid": "573a1390f29313caabcd42e8"},
    "plot": "A group of bandits stage a brazen train hold-up, only to find a determined posse hot on their heels.",
    "genres": ["Short", "Western"],
    "runtime": 11,
    "poster": "https://m.media-amazon.com/images/M/MV5BMTU3NjE5NzYtYTYyNS00MDVmLWIwYjgtMmYwYWIxZDYyNzU2XkEyXkFqcGdeQXVyNzQzNzQxNzI@._V1_SY1000_SX677_AL_.jpg",
    "title": "The Great Train Robbery",
    "fullplot": "Among the earliest existing films in American cinema - notable as the first film that presented "
    "a narrative story to tell - it depicts a group of cowboy outlaws who hold up a train and rob the passengers.",
    "released": {"$date": {"$numberLong": "-2085523200000"}},
    "lastupdated": "2015-08-13 00:27:59.177000000",
    "year": 1903,
    "imdb": {"rating": 7.4, "votes": 9847, "id": 439},
    "tomatoes": {
        "viewer": {"rating": 3.7, "numReviews": 2559, "meter": 75},
        "lastUpdated": {"$date": "2015-08-08T19:16:10Z"},
    },
    "num_mflix_comments": 0,
    "plot_embedding": {"$binary": {"base64": _vector(0x27, [0.5] * 1536), "subType": "09"}},
    "plot_embedding_voyage_3_large": {"$binary": {"base64": _vector(0x03, [1] * 2048), "subType": "09"}},
}


def test_a_film_reads_as_its_title_plot_poster_and_fields() -> None:
    (view,) = _views(FILM)

    assert view.header.title == "The Great Train Robbery"
    assert view.header.subtitle is not None and view.header.subtitle.kind == "text"
    fields = _fields(view)
    assert fields["Poster"].kind == "image"
    assert fields["Runtime"].kind == "number"
    # A year and an identifier are not amounts, so not grouped (D420).
    assert fields["Year"].model_dump()["text"] == "1903"
    assert fields["Genres"].kind == "list"
    assert fields["Released"].kind == "moment"
    assert fields["Last updated"].kind == "moment"
    # Text with a date and time but no offset names no zone, and stays text.
    assert fields["Lastupdated"].kind == "text"
    assert fields["_id"].kind == "code"
    # An identifier is not an amount (D420).
    assert fields["Id"].kind == "text"
    assert fields["Viewer › num reviews"].kind == "number"


def test_vectors_are_said_by_their_type_and_dimensions_never_drawn() -> None:
    (view,) = _views(FILM)

    vectors = _section(view, "Vectors and binary")
    assert vectors.collapsed
    said = {field.label: field.value for block in vectors.blocks if isinstance(block, FieldsBlock) for field in block.fields}
    assert said["Plot embedding"].model_dump() == {"kind": "text", "text": "vector, 1,536 × float32", "truncated": False}
    assert said["Plot embedding voyage 3 large"].model_dump()["text"] == "vector, 2,048 × int8"
    assert "Plot embedding" not in _fields(view) or _fields(view)["Plot embedding"].kind == "text"


def test_objects_become_sections_and_long_text_folds() -> None:
    (view,) = _views(FILM)

    assert not _section(view, "Imdb").collapsed
    assert not _section(view, "Tomatoes").collapsed
    assert _section(view, "Fullplot").collapsed
    # Sections do not nest: what lies deeper is a field named by its path.
    tomatoes = _section(view, "Tomatoes")
    labels = [field.label for block in tomatoes.blocks if isinstance(block, FieldsBlock) for field in block.fields]
    assert labels == ["Viewer › rating", "Viewer › num reviews", "Viewer › meter", "Last updated"]


def test_a_page_is_planned_once_so_its_cards_look_alike() -> None:
    first = {"_id": 1, "name": "Ada", "role": "admin", "age": 36, "status": "active"}
    second = {"age": 41, "status": "failed", "role": "user", "_id": 2, "name": "Linus"}
    third = {"_id": 3, "title": "Not a name", "age": 7}

    views = _views(first, second, third)

    assert [view.header.title for view in views] == ["Ada", "Linus", "3"]
    orders = [[field.label for field in view.blocks[0].fields] for view in views if isinstance(view.blocks[0], FieldsBlock)]
    assert orders[0] == orders[1] == ["Role", "Age", "_id"]
    assert views[0].header.state is not None and views[0].header.state.tone == "good"
    assert views[1].header.state is not None and views[1].header.state.tone == "bad"


def test_more_than_eight_fields_fold_the_rest() -> None:
    document = {f"field_{index}": index for index in range(12)}

    (view,) = _views(document)

    first = view.blocks[0]
    assert isinstance(first, FieldsBlock) and len(first.fields) == 8
    more = _section(view, "More fields")
    assert more.collapsed
    assert [field.label for block in more.blocks if isinstance(block, FieldsBlock) for field in block.fields] == [
        "Field 8", "Field 9", "Field 10", "Field 11"
    ]


def test_a_number_a_double_cannot_hold_stays_text() -> None:
    (view,) = _views(
        {
            "big": {"$numberLong": "9007199254740993"},
            "small": {"$numberLong": "42"},
            "price": {"$numberDecimal": "19.99"},
            "precise": {"$numberDecimal": "0.1000000000000000000000000001"},
            "plain": 12345678901234567890,
            "infinite": {"$numberDouble": "Infinity"},
        }
    )

    fields = _fields(view)
    assert fields["Big"].model_dump()["text"] == "9007199254740993"
    assert fields["Small"].model_dump() == {"kind": "number", "value": 42.0, "unit": None}
    assert fields["Price"].kind == "number"
    assert fields["Precise"].kind == "text"
    assert fields["Plain"].kind == "text"
    assert fields["Infinite"].kind == "text"


def test_a_secret_is_a_sensitive_pair() -> None:
    (view,) = _views({"user": "ada", "password": "hunter2", "auth": {"api_key": "k-1", "scope": "read"}})

    top = next(block for block in view.blocks if isinstance(block, PairsBlock))
    assert top.pairs[0].sensitive and top.pairs[0].value == "hunter2"
    auth = _section(view, "Auth")
    nested = next(block for block in auth.blocks if isinstance(block, PairsBlock))
    assert nested.pairs[0].name == "Api key" and nested.pairs[0].sensitive
    assert "Password" not in _fields(view)


def test_a_list_of_alike_objects_is_a_table_of_at_most_twelve_columns() -> None:
    rows = [{f"c{index}": index for index in range(15)}, {"c0": "x", "nested": {"a": 1}}]

    (view,) = _views({"rows": rows, "mixed": [1, "two", {"three": 3}]})

    section = _section(view, "Rows")
    table = section.blocks[0]
    assert isinstance(table, TableBlock)
    assert len(table.columns) == 12
    assert _fields(view)["Mixed"].kind == "code"


def test_a_dynamodb_item_reads_its_types() -> None:
    item = {
        "pk": {"S": "user#1"},
        "name": {"S": "Ada"},
        "score": {"N": "12.5"},
        "huge": {"N": "123456789012345678901234567890"},
        "tags": {"SS": ["a", "b"]},
        "lucky": {"NS": ["7", "13"]},
        "avatar": {"S": "https://example.com/a.png"},
        "homepage": {"S": "https://example.com/ada"},
        "blob": {"B": base64.b64encode(b"12345").decode()},
        "blobs": {"BS": [base64.b64encode(b"12").decode(), base64.b64encode(b"345").decode()]},
        "joined": {"S": "2024-01-02T03:04:05+00:00"},
        "admin": {"BOOL": True},
        "nothing": {"NULL": True},
        "profile": {"M": {"city": {"S": "London"}}},
        "odd": {"X": "1"},
    }

    (view,) = _views(item, notation="dynamodb_json")

    assert view.header.title == "Ada"
    fields = _fields(view)
    assert fields["Score"].kind == "number"
    assert fields["Huge"].kind == "text"
    assert fields["Tags"].model_dump()["items"] == ["a", "b"]
    assert fields["Lucky"].model_dump()["items"] == ["7", "13"]
    assert fields["Avatar"].kind == "image"
    assert fields["Homepage"].kind == "url"
    assert fields["Joined"].kind == "moment"
    assert fields["Admin"].kind == "boolean"
    assert fields["Nothing"].kind == "empty"
    assert fields["City"].kind == "text"
    assert fields["Odd"].kind == "code"
    binary = _section(view, "Vectors and binary")
    sizes = {field.label: field.value.model_dump() for block in binary.blocks if isinstance(block, FieldsBlock) for field in block.fields}
    assert sizes == {"Blob": {"kind": "bytes", "value": 5}, "Blobs": {"kind": "bytes", "value": 5}}


def test_a_dynamodb_item_is_titled_by_its_key_without_a_name() -> None:
    text = json.dumps({"pk": {"S": "order#7"}, "total": {"N": "3"}})
    item = DocumentItem(text=text, value=json_tree(jsontext.load(text)), title="order#7")

    (drawn,) = cards([item], "dynamodb_json")

    assert drawn.view is not None and drawn.view.header.title == "order#7"


def test_another_scheme_is_text_not_an_address() -> None:
    (view,) = _views({"a": "javascript:alert(1)", "b": "ftp://example.com/x", "c": "https://example.com"})

    fields = _fields(view)
    assert fields["A"].kind == "text"
    assert fields["B"].kind == "text"
    assert fields["C"].kind == "url"


def test_a_deep_document_stays_inside_the_ceilings() -> None:
    deep: dict[str, Any] = {"leaf": 1}
    for level in range(60):
        deep = {f"level{level}": deep}

    (view,) = _views({"deep": deep, "name": "deep"})

    assert view.header.title == "deep"
    assert any(value.kind == "code" for value in _fields(view).values())


def test_a_huge_document_stays_inside_the_ceilings() -> None:
    document: dict[str, Any] = {f"object_{index}": {"a": index, "b": "x" * 20_000} for index in range(300)}
    document.update({f"plain_{index}": index for index in range(800)})
    document["rows"] = [{"n": index} for index in range(900)]

    (view,) = _views(document)

    count = sum(1 + (len(block.blocks) if isinstance(block, SectionBlock) else 0) for block in view.blocks)
    assert count <= MAX_BLOCKS
    assert any(isinstance(block, NoticeBlock) for block in view.blocks)
    assert DocumentView.model_validate(view.model_dump()) == view


def test_a_document_too_large_to_draw_says_so() -> None:
    item = DocumentItem(text='{"_id": 1, "big": "', truncated=True, title=None)

    (drawn,) = cards([item], "extended_json")

    assert drawn.view is not None
    assert isinstance(drawn.view.blocks[0], NoticeBlock)
    assert drawn.text == item.text


def test_labels_are_the_names_made_readable() -> None:
    assert readable("num_mflix_comments") == "num mflix comments"
    assert readable("numReviews") == "num reviews"
    assert readable("imdbID") == "imdb ID"
    assert label(["viewer", "rating"]) == "Viewer › rating"
