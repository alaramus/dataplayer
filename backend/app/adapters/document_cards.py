"""A page of documents drawn as cards, by rules rather than by its source (D525).

Two steps. A document's tree is first read out of its notation — MongoDB's
Extended JSON, DynamoDB's typed JSON or a file's plain JSON — into plain kinds: text, a number, a
moment, an identifier, bytes, a vector. Then the page is planned once — which
field is the title, the summary, the picture, the state, and the order of the
fields — and every document is drawn by that plan, so cards of one collection
look alike although MongoDB keeps each document's fields in the order they
were set.

Nothing here belongs to a source: a source that answers documents has cards.
The labels are the document's own words made readable and are not translated;
only this module's own words go through `say()`.
"""

from __future__ import annotations

import base64
import binascii
import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

from app.adapters import jsontext
from app.adapters.content import JsonArray, JsonScalar, JsonValue
from app.adapters.documents import DocumentItem, Notation
from app.adapters.views import (
    MAX_BLOCKS,
    MAX_ROWS,
    MAX_TEXT,
    BooleanValue,
    BytesValue,
    DocumentView,
    EmptyValue,
    FieldsBlock,
    ImageValue,
    MomentValue,
    NoticeBlock,
    NumberValue,
    PairsBlock,
    SectionBlock,
    SectionChild,
    StateValue,
    TableBlock,
    Tone,
    UrlValue,
    ViewBlock,
    ViewField,
    ViewHeader,
    ViewPair,
    ViewValue,
    chips,
    code,
    table,
    text,
)
from app.core.translation import say

TITLE_NAMES = ("title", "name", "label", "displayName", "display_name", "subject", "headline")
SUMMARY_NAMES = ("plot", "description", "summary", "abstract", "excerpt", "about", "bio")
PICTURE_NAMES = frozenset(
    {"poster", "image", "avatar", "thumbnail", "logo", "photo", "picture", "cover", "icon"}
)
PICTURE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".avif", ".bmp")
STATE_NAMES = ("status", "state")
# A MongoDB document's identifier, shown after the fields under its own name.
ID = "_id"
SENSITIVE_PARTS = ("password", "passwd", "secret", "token", "api_key", "apikey", "private_key")

# The words of a state this module knows; any other word is neutral.
STATE_TONES: dict[str, Tone] = {
    **dict.fromkeys(
        (
            "active", "running", "ok", "success", "succeeded", "done", "completed",
            "complete", "healthy", "up", "enabled", "online", "ready", "published",
            "approved", "paid", "delivered", "available",
        ),
        "good",
    ),
    **dict.fromkeys(
        (
            "pending", "queued", "processing", "in_progress", "starting", "waiting",
            "scheduled", "running_late", "creating", "updating", "deleting",
        ),
        "busy",
    ),
    **dict.fromkeys(
        ("paused", "suspended", "warning", "degraded", "expired", "stale", "inactive", "disabled"),
        "warning",
    ),
    **dict.fromkeys(
        ("failed", "failure", "error", "errored", "down", "offline", "rejected", "dead", "crashed", "blocked"),
        "bad",
    ),
}

# How many plain fields a card shows before the rest fold into More fields.
FIRST_FIELDS = 8
# Sections past this many open folded.
OPEN_SECTIONS = 2
TABLE_COLUMNS = 12
LONG_TEXT = 160
# A list of more numbers than this is taken for a vector (D525's known limit).
VECTOR_LENGTH = 30
# Deeper than this, a value is drawn as its JSON rather than walked.
MAX_DEPTH = 16
# Blocks kept back for More fields, Vectors and binary and the notice that
# says what did not fit.
RESERVED_BLOCKS = 6

_ISO_MOMENT = re.compile(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:?\d{2})$")
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
_VECTOR_TYPES = {0x03: "int8", 0x27: "float32", 0x10: "bits"}

# --- plain kinds -----------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Ident:
    text: str


@dataclass(frozen=True, slots=True)
class Moment:
    value: datetime


@dataclass(frozen=True, slots=True)
class Number:
    """A number as written; a double only where that loses nothing (D23)."""

    text: str

    @property
    def exact(self) -> float | None:
        try:
            exact = Decimal(self.text)
            value = float(exact)
        except (InvalidOperation, ValueError, OverflowError):
            return None
        if not exact.is_finite() or value != value or Decimal(repr(value)) != exact:
            return None
        return value


@dataclass(frozen=True, slots=True)
class Blob:
    size: int


@dataclass(frozen=True, slots=True)
class Vector:
    dimensions: int
    element: str


@dataclass(frozen=True, slots=True)
class Other:
    """Anything with no plainer reading, drawn as its JSON."""

    raw: Any


@dataclass(slots=True)
class Obj:
    fields: dict[str, Read]
    raw: Any


@dataclass(slots=True)
class Seq:
    items: list[Read]
    raw: Any


type Read = str | bool | None | Ident | Moment | Number | Blob | Vector | Other | Obj | Seq


# --- step one: a notation read into plain kinds ------------------------------------


def raw_of(tree: JsonValue) -> Any:
    """The tree back as `jsontext.load` gives it, numbers kept as written."""
    if isinstance(tree, JsonScalar):
        if tree.kind == "null":
            return None
        if tree.kind == "boolean":
            return tree.value == "true"
        if tree.kind == "number":
            return jsontext.JsonNumber(tree.value or "0")
        return tree.value or ""
    if isinstance(tree, JsonArray):
        return [raw_of(item) for item in tree.items]
    return {entry.name: raw_of(entry.value) for entry in tree.entries}


def read(raw: Any, notation: Notation) -> Read:
    return _READERS[notation](raw)


def _read_scalar(raw: Any) -> Read:
    if raw is None or isinstance(raw, bool):
        return raw
    if isinstance(raw, jsontext.JsonNumber):
        return Number(raw.text)
    if isinstance(raw, str):
        return _moment_of_text(raw) or raw
    return Other(raw)


def _moment_of_text(value: str) -> Moment | None:
    """ISO text with a date, a time and an offset; without an offset the zone
    is unknown, and text it stays."""
    if not _ISO_MOMENT.match(value):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return Moment(parsed) if parsed.tzinfo is not None else None


def _read_plain(raw: Any) -> Read:
    """JSON as written: no key is a type, so `$date` is a field (D535)."""
    if isinstance(raw, list):
        return Seq([_read_plain(item) for item in raw], raw)
    if isinstance(raw, dict):
        return Obj({key: _read_plain(value) for key, value in raw.items()}, raw)
    return _read_scalar(raw)


def _read_extended(raw: Any) -> Read:
    if isinstance(raw, list):
        return Seq([_read_extended(item) for item in raw], raw)
    if not isinstance(raw, dict):
        return _read_scalar(raw)
    if raw and all(isinstance(key, str) and key.startswith("$") for key in raw):
        return _extended_value(raw)
    return Obj({key: _read_extended(value) for key, value in raw.items()}, raw)


def _extended_value(raw: dict[str, Any]) -> Read:
    """One of Extended JSON's `$` wrappers; an unknown one is drawn as JSON."""
    if len(raw) == 1:
        (key, value), = raw.items()
        if key == "$oid" and isinstance(value, str):
            return Ident(value)
        if key == "$uuid" and isinstance(value, str):
            return Ident(value)
        if key in ("$numberInt", "$numberLong", "$numberDouble", "$numberDecimal") and isinstance(value, str):
            return Number(value)
        if key == "$date":
            return _extended_date(value) or Other(raw)
        if key == "$binary" and isinstance(value, dict):
            return _binary(value.get("base64"), value.get("subType")) or Other(raw)
    if set(raw) == {"$binary", "$type"}:
        return _binary(raw["$binary"], raw["$type"]) or Other(raw)
    return Other(raw)


def _extended_date(value: Any) -> Moment | None:
    if isinstance(value, str):
        return _moment_of_text(value)
    if isinstance(value, jsontext.JsonNumber):
        millis = value.text
    elif isinstance(value, dict) and isinstance(value.get("$numberLong"), str):
        millis = value["$numberLong"]
    else:
        return None
    try:
        return Moment(_EPOCH + timedelta(milliseconds=int(millis)))
    except (ValueError, OverflowError):
        return None


def _decoded(encoded: Any) -> bytes | None:
    if not isinstance(encoded, str):
        return None
    try:
        return base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError):
        return None


def _binary(encoded: Any, subtype: Any) -> Read | None:
    data = _decoded(encoded)
    if data is None or not isinstance(subtype, str):
        return None
    try:
        kind = int(subtype, 16)
    except ValueError:
        return None
    if kind == 4 and len(data) == 16:
        return Ident(str(UUID(bytes=data)))
    if kind == 9 and len(data) >= 2:
        return _bson_vector(data) or Blob(len(data))
    return Blob(len(data))


def _bson_vector(data: bytes) -> Vector | None:
    """BSON's vector: a byte naming the element type, a byte of padding bits,
    then the elements."""
    element = _VECTOR_TYPES.get(data[0])
    body = len(data) - 2
    if element == "int8":
        return Vector(body, element)
    if element == "float32" and body % 4 == 0:
        return Vector(body // 4, element)
    if element == "bits":
        return Vector(max(body * 8 - data[1], 0), element)
    return None


def _read_dynamodb_item(raw: Any) -> Read:
    if not isinstance(raw, dict):
        return Other(raw)
    return Obj({key: _read_dynamodb(value) for key, value in raw.items()}, raw)


def _read_dynamodb(raw: Any) -> Read:
    """One typed value, `{"S": "text"}`; a value of no known type is JSON."""
    if not isinstance(raw, dict) or len(raw) != 1:
        return Other(raw)
    (kind, value), = raw.items()
    match kind:
        case "S" if isinstance(value, str):
            return _moment_of_text(value) or value
        case "N" if isinstance(value, str):
            return Number(value)
        case "BOOL" if isinstance(value, bool):
            return value
        case "NULL":
            return None
        case "M" if isinstance(value, dict):
            return Obj({key: _read_dynamodb(item) for key, item in value.items()}, raw)
        case "L" if isinstance(value, list):
            return Seq([_read_dynamodb(item) for item in value], raw)
        case "SS" if isinstance(value, list):
            return Seq([str(item) for item in value], raw)
        case "NS" if isinstance(value, list):
            return Seq([Number(str(item)) for item in value], raw)
        case "B":
            data = _decoded(value)
            return Other(raw) if data is None else Blob(len(data))
        case "BS" if isinstance(value, list):
            sizes = [_decoded(item) for item in value]
            if any(data is None for data in sizes):
                return Other(raw)
            return Blob(sum(len(data or b"") for data in sizes))
    return Other(raw)


_READERS: dict[Notation, Callable[[Any], Read]] = {
    "extended_json": _read_extended,
    "dynamodb_json": _read_dynamodb_item,
    "plain_json": _read_plain,
}


# --- step two: the page planned ---------------------------------------------------


@dataclass(slots=True)
class Plan:
    order: list[str] = field(default_factory=list)
    title: str | None = None
    summary: str | None = None
    picture: str | None = None
    state: str | None = None

    @property
    def placed(self) -> set[str]:
        return {name for name in (self.title, self.summary, self.picture, self.state) if name}


def plan(documents: Sequence[Obj]) -> Plan:
    order: dict[str, None] = {}
    for document in documents:
        order.update(dict.fromkeys(document.fields))
    found = Plan(order=list(order))

    def held(name: str, test: Callable[[Read], bool]) -> bool:
        count = sum(1 for document in documents if name in document.fields and test(document.fields[name]))
        return count > 0 and count * 2 >= len(documents)

    found.title = next((name for name in TITLE_NAMES if held(name, _is_text)), None)
    found.summary = next((name for name in SUMMARY_NAMES if held(name, _is_text)), None)
    found.picture = next((name for name in found.order if held(name, _picture_test(name))), None)
    found.state = next((name for name in STATE_NAMES if held(name, _is_text)), None)
    return found


def _is_text(value: Read) -> bool:
    return isinstance(value, str) and value.strip() != ""


def _web_address(value: Read) -> str | None:
    if not isinstance(value, str) or len(value) > MAX_TEXT:
        return None
    try:
        parts = urlsplit(value.strip())
    except ValueError:
        return None
    if parts.scheme.lower() not in ("http", "https") or not parts.hostname:
        return None
    return value.strip()


def _picture_test(name: str) -> Callable[[Read], bool]:
    def test(value: Read) -> bool:
        address = _web_address(value)
        if address is None:
            return False
        return name.lower() in PICTURE_NAMES or urlsplit(address).path.lower().endswith(PICTURE_EXTENSIONS)

    return test


# --- step two: each document drawn by the plan ----------------------------------


def readable(name: str) -> str:
    """A field's name as words: `num_mflix_comments` and `numMflixComments`
    are both "num mflix comments"; acronyms keep their capitals."""
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", name)
    words = [word for word in re.split(r"[\s_\-.]+", spaced) if word]
    return " ".join(word if word.isupper() and len(word) > 1 else word.lower() for word in words) or name


def label(path: Sequence[str]) -> str:
    joined = " › ".join(readable(part) for part in path) or "—"
    return (joined[:1].upper() + joined[1:])[:200]


def _is_sensitive(name: str) -> bool:
    lowered = name.lower()
    return any(part in lowered for part in SENSITIVE_PARTS)


def _is_identifier(name: str) -> bool:
    return name.lower() == "id" or name.endswith("_id") or name.endswith("Id") or name.endswith("ID")


def _is_year(name: str) -> bool:
    """A year is read as written: 1903, not 1,903."""
    return name.lower() == "year" or name.endswith("_year") or name.endswith("Year")


def _json_text(raw: Any) -> str:
    return jsontext.encode(raw)


def _scalar_text(value: Read) -> str:
    """A value as one line of text: a chip, a sensitive pair, a cell."""
    match value:
        case str():
            return value
        case bool():
            return "true" if value else "false"
        case None:
            return ""
        case Ident(text=found) | Number(text=found):
            return found
        case Moment(value=moment):
            return moment.isoformat()
        case Obj(raw=raw) | Seq(raw=raw) | Other(raw=raw):
            return _json_text(raw)
    return _binary_words(value) or ""


def _binary_words(value: Read) -> str | None:
    match value:
        case Vector(dimensions=dimensions, element=element):
            return say("vector, {dimensions} × {element}", dimensions=f"{dimensions:,}", element=element)
        case Seq(items=items) if _is_vector(value):
            return say("vector, {dimensions} × {element}", dimensions=f"{len(items):,}", element="number")
    return None


def _is_vector(value: Read) -> bool:
    return isinstance(value, Seq) and len(value.items) > VECTOR_LENGTH and all(
        isinstance(item, Number) for item in value.items
    )


def _is_binary(value: Read) -> bool:
    return isinstance(value, Blob | Vector) or _is_vector(value)


def _is_chips(value: Read) -> bool:
    return isinstance(value, Seq) and bool(value.items) and all(
        isinstance(item, str | Number) for item in value.items
    )


def _is_rows(value: Read) -> bool:
    return isinstance(value, Seq) and bool(value.items) and all(isinstance(item, Obj) for item in value.items)


def _is_long_text(value: Read) -> bool:
    return isinstance(value, str) and len(value) > LONG_TEXT


def _plain_value(name: str, value: Read) -> ViewValue:
    """A value that fits on a field's line."""
    match value:
        case str():
            address = _web_address(value)
            return UrlValue(href=address) if address else text(value)
        case bool():
            return BooleanValue(value=value)
        case None:
            return EmptyValue()
        case Ident(text=found):
            return code(found)
        case Moment(value=moment):
            return MomentValue(value=moment)
        case Number(text=found):
            exact = value.exact
            if exact is None or _is_identifier(name) or _is_year(name):
                return text(found)
            return NumberValue(value=exact)
        case Blob(size=size):
            return BytesValue(value=size)
        case Vector():
            return text(_binary_words(value) or "")
        case Seq(items=items) if not items:
            return EmptyValue()
        case Seq(items=items) if _is_chips(value) and not _is_vector(value):
            return chips([_scalar_text(item) for item in items])
        case Obj(fields=fields) if not fields:
            return EmptyValue()
        case Obj(raw=raw) | Seq(raw=raw) | Other(raw=raw):
            return code(_json_text(raw))
    return EmptyValue()


def _cell(name: str, value: Read) -> ViewValue:
    if isinstance(value, Obj | Seq) and not (isinstance(value, Seq) and _is_chips(value)):
        return code(_json_text(value.raw))
    if _is_binary(value):
        return text(_binary_words(value) or "") if not isinstance(value, Blob) else BytesValue(value=value.size)
    return _plain_value(name, value)


@dataclass(slots=True)
class _Card:
    """What one document's fields became, gathered before blocks are laid."""

    fields: list[ViewField] = field(default_factory=list)
    sensitive: list[ViewPair] = field(default_factory=list)
    sections: list[SectionBlock] = field(default_factory=list)
    binary: list[ViewField] = field(default_factory=list)


@dataclass(slots=True)
class _Section:
    """A section being filled: its fields, then its secrets."""

    fields: list[ViewField] = field(default_factory=list)
    sensitive: list[ViewPair] = field(default_factory=list)

    def blocks(self) -> list[SectionChild]:
        found: list[SectionChild] = []
        if self.fields:
            found.append(FieldsBlock(fields=self.fields[:MAX_ROWS]))
        if self.sensitive:
            found.append(PairsBlock(pairs=self.sensitive[:MAX_ROWS], omitted=max(len(self.sensitive) - MAX_ROWS, 0)))
        return found


def _table(columns_of: Iterable[Obj]) -> TableBlock:
    rows = list(columns_of)
    names: dict[str, None] = {}
    for row in rows:
        names.update(dict.fromkeys(row.fields))
    columns = list(names)[:TABLE_COLUMNS]
    return table(
        [label([name]) for name in columns],
        [
            [_cell(name, row.fields[name]) if name in row.fields else EmptyValue() for name in columns]
            for row in rows
        ],
    )


def _walk(
    card: _Card, section: _Section, path: list[str], value: Read, depth: int
) -> None:
    """Lay a value found inside a top-level object out in its section."""
    name = path[-1]
    relative = path[1:]
    if _is_sensitive(name) and not isinstance(value, Obj):
        section.sensitive.append(ViewPair(name=label(relative), value=_clip(_scalar_text(value)), sensitive=True))
    elif _is_binary(value):
        card.binary.append(ViewField(label=label(path), value=_cell(name, value)))
    elif isinstance(value, Obj) and value.fields and depth < MAX_DEPTH:
        for key, item in value.fields.items():
            _walk(card, section, [*path, key], item, depth + 1)
    elif _is_rows(value) and depth < MAX_DEPTH:
        assert isinstance(value, Seq)
        card.sections.append(
            SectionBlock(title=label(path), collapsed=True, blocks=[_table(_objects(value))])
        )
    else:
        section.fields.append(ViewField(label=label(relative), value=_plain_value(name, value)))


def _objects(value: Seq) -> list[Obj]:
    return [item for item in value.items if isinstance(item, Obj)]


def _top_field(card: _Card, name: str, value: Read) -> None:
    if _is_sensitive(name) and not isinstance(value, Obj):
        card.sensitive.append(ViewPair(name=label([name]), value=_clip(_scalar_text(value)), sensitive=True))
    elif _is_binary(value):
        card.binary.append(ViewField(label=label([name]), value=_cell(name, value)))
    elif isinstance(value, Obj) and value.fields:
        section = _Section()
        nested: list[SectionBlock] = []
        held, card.sections = card.sections, nested
        for key, item in value.fields.items():
            _walk(card, section, [name, key], item, 1)
        card.sections = held
        card.sections.append(SectionBlock(title=label([name]), blocks=section.blocks()))
        card.sections.extend(nested)
    elif _is_rows(value):
        assert isinstance(value, Seq)
        card.sections.append(SectionBlock(title=label([name]), blocks=[_table(_objects(value))]))
    elif _is_long_text(value):
        card.sections.append(
            SectionBlock(
                title=label([name]),
                collapsed=True,
                blocks=[FieldsBlock(fields=[ViewField(label=label([name]), value=_plain_value(name, value))])],
            )
        )
    else:
        card.fields.append(ViewField(label=label([name]), value=_plain_value(name, value)))


def _clip(value: str) -> str:
    return value[:MAX_TEXT]


def _header(document: Obj, found: Plan, fallback: str) -> ViewHeader:
    title = document.fields.get(found.title) if found.title else None
    summary = document.fields.get(found.summary) if found.summary else None
    state = document.fields.get(found.state) if found.state else None
    return ViewHeader(
        title=_clip(title.strip()) if isinstance(title, str) and title.strip() else fallback,
        subtitle=text(summary) if isinstance(summary, str) and summary.strip() else None,
        state=_state(state) if isinstance(state, str) and state.strip() else None,
    )


def _state(word: str) -> StateValue:
    key = re.sub(r"[\s\-]+", "_", word.strip().lower())
    return StateValue(word=word.strip()[:200], tone=STATE_TONES.get(key, "neutral"))


def _fallback_title(item: DocumentItem, document: Obj | None) -> str:
    if item.title:
        return _clip(item.title)
    return _identifier_title(document) or say("Document")


def _identifier_title(document: Obj | None) -> str | None:
    identifier = document.fields.get(ID) if document else None
    if identifier is not None:
        found = _scalar_text(identifier).strip()
        if found:
            return _clip(found)
    return None


def draw(item: DocumentItem, document: Obj, found: Plan) -> DocumentView:
    return _drawn(document, found, _fallback_title(item, document))


def _drawn(document: Obj, found: Plan, fallback: str) -> DocumentView:
    card = _Card()
    placed = found.placed
    for name in found.order:
        if name in placed or name == ID or name not in document.fields:
            continue
        _top_field(card, name, document.fields[name])

    blocks: list[ViewBlock] = []
    first = card.fields[:FIRST_FIELDS]
    if found.picture and isinstance(address := _web_address(document.fields.get(found.picture)), str):
        first.insert(0, ViewField(label=label([found.picture]), value=ImageValue(href=address)))
    if ID in document.fields:
        first.append(ViewField(label=ID, value=_cell(ID, document.fields[ID])))
    if first:
        blocks.append(FieldsBlock(fields=first))
    if card.sensitive:
        blocks.append(PairsBlock(pairs=card.sensitive[:MAX_ROWS], omitted=max(len(card.sensitive) - MAX_ROWS, 0)))

    budget = MAX_BLOCKS - RESERVED_BLOCKS - len(blocks)
    left_out = 0
    opened = 0
    for section in card.sections:
        cost = 1 + len(section.blocks)
        if cost > budget:
            left_out += 1
            continue
        budget -= cost
        # Long text and deeper tables open folded already; only the rest
        # spend the open places.
        if not section.collapsed:
            opened += 1
            if opened > OPEN_SECTIONS:
                section = section.model_copy(update={"collapsed": True})
        blocks.append(section)

    rest = card.fields[FIRST_FIELDS:]
    if rest:
        blocks.append(
            SectionBlock(title=say("More fields"), collapsed=True, blocks=[FieldsBlock(fields=rest[:MAX_ROWS])])
        )
    if card.binary:
        blocks.append(
            SectionBlock(
                title=say("Vectors and binary"), collapsed=True, blocks=[FieldsBlock(fields=card.binary[:MAX_ROWS])]
            )
        )
    if left_out:
        blocks.append(
            NoticeBlock(text=say("{count} more sections are only in the tree", count=left_out))
        )
    return DocumentView(header=_header(document, found, fallback), blocks=blocks)


def cards(items: Sequence[DocumentItem], notation: Notation) -> list[DocumentItem]:
    """The page's items, each carrying its card."""
    read_out: list[Obj | None] = []
    for item in items:
        value = read(raw_of(item.value), notation) if item.value is not None else None
        read_out.append(value if isinstance(value, Obj) else None)
    found = plan([document for document in read_out if document is not None])
    return [
        item.model_copy(update={"view": _card(item, document, found)})
        for item, document in zip(items, read_out, strict=True)
    ]


def plain_cards(objects: Sequence[dict[str, Any]], fallback: Callable[[int], str]) -> list[DocumentView]:
    """Objects read from a file as plain JSON, one page drawn by one plan as
    `cards` draws a source's page (D535). `fallback(index)` titles a card
    whose object names no title, `_id` or otherwise."""
    documents = [Obj({key: _read_plain(value) for key, value in raw.items()}, raw) for raw in objects]
    found = plan(documents)
    return [
        _drawn(document, found, _identifier_title(document) or fallback(index))
        for index, document in enumerate(documents)
    ]


def _card(item: DocumentItem, document: Obj | None, found: Plan) -> DocumentView:
    if document is None:
        return DocumentView(
            header=ViewHeader(title=_fallback_title(item, None)),
            blocks=[NoticeBlock(text=say("This document is too large to draw as a card"))]
            if item.value is None
            else [FieldsBlock(fields=[ViewField(label=say("Document"), value=code(item.text))])],
        )
    return draw(item, document, found)
