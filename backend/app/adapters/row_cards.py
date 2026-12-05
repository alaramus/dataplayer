"""A page of rows drawn as cards, by the rules every page of documents is (D543).

The page is the grid's: the same request, read through the same cache, so
switching between the table and the cards shows the same rows. Each row is
read into plain values by its column's type category and handed to
`plain_cards` (D525). A source may lay its cards out with a `RowCard`; without
one, the rules choose the title, the summary and the state.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.adapters import jsontext
from app.adapters.document_cards import plain_cards, readable
from app.adapters.fetch import FetchColumn, FetchResult
from app.adapters.row_commands import RowCommand
from app.adapters.views import MAX_TEXT, DeferredRead, DocumentView, SectionBlock, text
from app.core.translation import say


@dataclass(frozen=True)
class RowDeferred:
    """A section read when opened, named by one column of the row."""

    # Translatable, through `say()` when drawn.
    title: str
    column: str
    # The node id is this prefix and the column's value; the column is the
    # source's own, so the id is too.
    node_prefix: str


@dataclass(frozen=True)
class RowCard:
    """How a source wants one node's rows laid out as cards."""

    # Joined by a dot: ("schema", "name") is `demo_lab.citext_eq`.
    title: tuple[str, ...] = ()
    subtitle: str | None = None
    # Boolean columns drawn as one list of the true ones, under `flags_name`.
    flags: tuple[str, ...] = ()
    flags_name: str = "flags"
    hidden: tuple[str, ...] = ()
    deferred: RowDeferred | None = None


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


def row_cards(
    result: FetchResult,
    card: RowCard | None,
    offset: int,
    commands: list[RowCommand] | None = None,
) -> RowCardsPage:
    laid = card or RowCard()
    columns = result.columns
    left_off = {*laid.title, *laid.flags, *laid.hidden}
    if laid.subtitle:
        left_off.add(laid.subtitle)
    objects: list[dict[str, Any]] = []
    titles: list[str | None] = []
    subtitles: list[str | None] = []
    deferred: list[DeferredRead | None] = []
    for row in result.rows:
        raw = {column.name: value for column, value in zip(columns, row, strict=True)}
        values = {column.name: _typed(column, raw[column.name]) for column in columns}
        found: dict[str, Any] = {}
        if laid.flags:
            found[laid.flags_name] = [readable(name) for name in laid.flags if values.get(name) is True]
        found.update({name: value for name, value in values.items() if name not in left_off})
        objects.append(found)
        titles.append(".".join(part for name in laid.title if (part := raw.get(name))) or None)
        subtitles.append(raw.get(laid.subtitle) if laid.subtitle else None)
        deferred.append(_deferred(laid.deferred, raw))
    views = plain_cards(objects, lambda index: titles[index] or say("Row {number}", number=offset + index + 1))
    return RowCardsPage(
        items=[
            _finished(view, titles[index], subtitles[index], deferred[index], laid)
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
    laid: RowCard,
) -> DocumentView:
    header = view.header
    if title:
        # A source's title wins over a column the rules found titled `name`.
        header = header.model_copy(update={"title": title[:MAX_TEXT]})
    if laid.subtitle:
        header = header.model_copy(update={"subtitle": text(subtitle) if subtitle else None})
    blocks = list(view.blocks)
    if deferred is not None and laid.deferred is not None:
        blocks.append(
            SectionBlock(title=say(laid.deferred.title), collapsed=True, blocks=[], deferred=deferred)
        )
    return view.model_copy(update={"header": header, "blocks": blocks})


def _deferred(plan: RowDeferred | None, raw: Mapping[str, str | None]) -> DeferredRead | None:
    if plan is None:
        return None
    value = raw.get(plan.column)
    return DeferredRead(node_id=f"{plan.node_prefix}{value}", representation="sql") if value else None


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
