"""A page of rows drawn as cards, by the rules every page of documents is (D543).

The page is the grid's: the same request, read through the same cache, so
switching between the table and the cards shows the same rows. Each row is
read into plain values by its column's type category and handed to
`plain_cards` (D525). A source may lay its cards out with a `RowCard`; without
one, the rules choose the title, the summary and the state.
"""

import json
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.adapters import jsontext
from app.adapters.document_cards import label, plain_cards, readable
from app.adapters.fetch import FetchColumn, FetchResult
from app.adapters.representations import NodeRepresentation
from app.adapters.row_commands import RowCommand
from app.adapters.views import (
    MAX_TEXT,
    CodeValue,
    DeferredRead,
    DocumentView,
    FieldsBlock,
    SectionBlock,
    Tone,
    ViewField,
    text,
)
from app.core.translation import N_, say


@dataclass(frozen=True)
class RowDeferred:
    """A section read when opened, named by columns of the row."""

    # Translatable, through `say()` when drawn.
    title: str
    # The node id is the prefix and the one column's value, or the values of
    # several as a JSON list, so a name holding any character stays one part.
    columns: tuple[str, ...]
    node_prefix: str


@dataclass(frozen=True)
class RowCard:
    """How a source wants one node's rows laid out as cards."""

    # Joined by `joiner`: ("schema", "name") is `demo_lab.citext_eq`.
    title: tuple[str, ...] = ()
    joiner: str = "."
    subtitle: str | None = None
    # Boolean columns, or `Y`/`N` ones, drawn as one list of the set ones,
    # under `flags_name`.
    flags: tuple[str, ...] = ()
    flags_name: str = "flags"
    hidden: tuple[str, ...] = ()
    # Columns holding a statement, drawn monospaced with a copy button after
    # the other fields: a trigger's SQL that the report already read.
    code: tuple[str, ...] = ()
    deferred: RowDeferred | None = None
    # Whether the node opens as these cards rather than as its table.
    opens: bool = False


SheetKind = Literal["text", "number", "bytes", "kibibytes", "moment", "seconds", "milliseconds", "boolean", "list"]


@dataclass(frozen=True)
class SheetGroup:
    """Pairs drawn under one title, in the order named here."""

    # Translatable, through `say()` when drawn.
    title: str
    # A pair's name as the report writes it; English a report words with
    # `say()` matches as well.
    names: tuple[str, ...]


@dataclass(frozen=True)
class SheetState:
    """A pair whose value says whether all is well, drawn in a tone."""

    name: str
    # Values meaning all is well, compared without case; any other is
    # `otherwise`. Empty: every value is neutral, drawn as a state all the same.
    good: tuple[str, ...] = ()
    otherwise: Tone = "warning"
    # Also the card's own state, in its head beside the title.
    heads: bool = False


@dataclass(frozen=True)
class SheetCard:
    """A report of a name and a value per row drawn as one card (D543): the
    report's passport rather than a card a pair. A report of one column is one
    card of its values as a list."""

    # Translatable; the report's own title where it is left empty (`laid_out`).
    title: str = field(default="")
    # Pairs whose values title the card and stand under the title.
    title_from: str | None = None
    subtitle_from: str | None = None
    groups: tuple[SheetGroup, ...] = ()
    # How a pair's value is read where guessing would be wrong; others are
    # guessed from the text (a whole number, true or false, a moment, a list).
    kinds: tuple[tuple[str, SheetKind], ...] = ()
    states: tuple[SheetState, ...] = ()
    opens: bool = False


CardLayout = RowCard | SheetCard


def laid_out(card: CardLayout | None, title: str) -> CardLayout | None:
    """A report's layout, a sheet titled by the report where it names nothing."""
    if isinstance(card, SheetCard) and not card.title:
        return replace(card, title=title)
    return card


# Translatable, through `worded_titles` where a source lists its nodes.
ROW_CARDS_REPRESENTATION = NodeRepresentation(kind="row_cards", title=N_("View as cards"))


def table_and_cards(table: NodeRepresentation, card: CardLayout | None) -> list[NodeRepresentation]:
    """A node's table and, where it lays its rows out, its cards, in the order
    it opens them (D543)."""
    if card is None:
        return [table]
    return [ROW_CARDS_REPRESENTATION, table] if card.opens else [table, ROW_CARDS_REPRESENTATION]


class RowCardsPage(BaseModel):
    """A page of the grid's rows, each drawn as a card."""

    model_config = ConfigDict(extra="forbid")

    items: list[DocumentView]
    has_more: bool
    offset: int = Field(ge=0)
    # As the grid reads it again, when the source asked for that (D67).
    refresh_seconds: int | None = None
    # What may be done to one of these rows, as the grid is told (D70), and
    # for each card the values of the columns those commands read: the one
    # naming the row and the one saying whether a command applies to it.
    row_commands: list[RowCommand] = Field(default_factory=list)
    row_keys: list[dict[str, str | None]] = Field(default_factory=list)
    # The whole report as one card: nothing to page through.
    single: bool = False


def row_cards(
    result: FetchResult,
    card: RowCard | None,
    offset: int,
    commands: list[RowCommand] | None = None,
) -> RowCardsPage:
    laid = card or RowCard()
    columns = result.columns
    left_off = {*laid.title, *laid.flags, *laid.hidden, *laid.code}
    if laid.subtitle:
        left_off.add(laid.subtitle)
    objects: list[dict[str, Any]] = []
    titles: list[str | None] = []
    subtitles: list[str | None] = []
    deferred: list[DeferredRead | None] = []
    codes: list[list[ViewField]] = []
    for row in result.rows:
        raw = {column.name: value for column, value in zip(columns, row, strict=True)}
        values = {column.name: _typed(column, raw[column.name]) for column in columns}
        found: dict[str, Any] = {}
        if laid.flags:
            found[laid.flags_name] = [readable(name) for name in laid.flags if _set(values.get(name))]
        found.update({name: value for name, value in values.items() if name not in left_off})
        objects.append(found)
        titles.append(laid.joiner.join(part for name in laid.title if (part := raw.get(name))) or None)
        subtitles.append(raw.get(laid.subtitle) if laid.subtitle else None)
        deferred.append(_deferred(laid.deferred, raw))
        codes.append(
            [
                ViewField(label=label((name,)), value=CodeValue(text=written[:MAX_TEXT], truncated=len(written) > MAX_TEXT))
                for name in laid.code
                if (written := raw.get(name))
            ]
        )
    views = plain_cards(objects, lambda index: titles[index] or say("Row {number}", number=offset + index + 1))
    return RowCardsPage(
        items=[
            _finished(view, titles[index], subtitles[index], deferred[index], codes[index], laid)
            for index, view in enumerate(views)
        ],
        has_more=result.has_more,
        offset=offset,
        refresh_seconds=result.refresh_seconds,
        row_commands=commands or [],
        row_keys=_keys(result, commands or []),
    )


def _keys(result: FetchResult, commands: list[RowCommand]) -> list[dict[str, str | None]]:
    """Each row's values in the columns its commands read, and no others."""
    if not commands:
        return []
    read = {command.identified_by for command in commands} | {
        command.applies_when.column for command in commands if command.applies_when is not None
    }
    at = [(index, column.name) for index, column in enumerate(result.columns) if column.name in read]
    return [{name: row[index] for index, name in at} for row in result.rows]


def _finished(
    view: DocumentView,
    title: str | None,
    subtitle: str | None,
    deferred: DeferredRead | None,
    code: list[ViewField],
    laid: RowCard,
) -> DocumentView:
    header = view.header
    if title:
        # A source's title wins over a column the rules found titled `name`.
        header = header.model_copy(update={"title": title[:MAX_TEXT]})
    if laid.subtitle:
        header = header.model_copy(update={"subtitle": text(subtitle) if subtitle else None})
    blocks = list(view.blocks)
    if code:
        blocks.append(FieldsBlock(fields=code))
    if deferred is not None and laid.deferred is not None:
        blocks.append(
            SectionBlock(title=say(laid.deferred.title), collapsed=True, blocks=[], deferred=deferred)
        )
    return view.model_copy(update={"header": header, "blocks": blocks})


def _deferred(plan: RowDeferred | None, raw: Mapping[str, str | None]) -> DeferredRead | None:
    if plan is None:
        return None
    values = [raw.get(column) for column in plan.columns]
    if not all(values):
        return None
    named = values[0] if len(values) == 1 else json.dumps(values, ensure_ascii=False)
    return DeferredRead(node_id=f"{plan.node_prefix}{named}", representation="sql")


def _set(value: Any) -> bool:
    """Whether a flag is on: a boolean, or the `Y` MySQL keeps in an enum of
    `N` and `Y` where another server would keep a boolean."""
    return value is True or value == "Y"


def _typed(column: FetchColumn, value: str | None) -> Any:
    """A cell's text as the plain value its column's type says it is."""
    if value is None:
        return None
    match column.type.category:
        case "boolean":
            lowered = value.lower()
            if lowered in ("true", "t"):
                return True
            if lowered in ("false", "f"):
                return False
            return value
        case "number":
            return jsontext.JsonNumber(value)
        case "datetime":
            return _moment(value)
        case "json":
            try:
                return jsontext.load(value)
            except (ValueError, RecursionError):
                return value
    return value


def _moment(value: str) -> str:
    """ISO text with its offset, which the rules read as a moment; a time
    without an offset names no zone and stays as written."""
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return value
    return parsed.isoformat() if parsed.tzinfo is not None else value
