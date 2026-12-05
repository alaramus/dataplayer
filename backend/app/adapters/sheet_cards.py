"""A report of names and values drawn as one card, its passport (D543).

Every report a source publishes may be read as cards. A list of things is a
card a row (`row_cards`); a report of a name and a value per row would be a
card a line that way, so it is one card instead: the pairs grouped under
titles, each value read as what it is — a size, a moment, a count, a flag —
and a pair that says whether all is well drawn in a tone. A report of one
column is one card of its values as a list.
"""

import json
import re
from datetime import datetime

from app.adapters.document_cards import label
from app.adapters.fetch import FetchResult
from app.adapters.row_cards import RowCardsPage, SheetCard, SheetKind, SheetState
from app.adapters.views import (
    MAX_ROWS,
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
    ViewBlock,
    ViewField,
    ViewHeader,
    ViewValue,
    chips,
    text,
)
from app.core.translation import N_, say

_OTHER = N_("Other")
_VALUES = N_("Values")
_TRUE = ("true", "yes")
_FALSE = ("false", "no")


def sheet_card(result: FetchResult, card: SheetCard) -> RowCardsPage:
    """The whole report as one card; no card at all for a report with no rows."""
    if not result.rows:
        return RowCardsPage(items=[], has_more=False, offset=0, refresh_seconds=result.refresh_seconds, single=True)
    if len(result.columns) == 1:
        blocks: list[ViewBlock] = [
            FieldsBlock(
                fields=[ViewField(label=say(_VALUES), value=chips([str(row[0]) for row in result.rows if row[0] is not None]))]
            )
        ]
        values = [str(row[0]) for row in result.rows if row[0] is not None]
        heads = next((state for state in card.states if state.heads), None)
        # One state for the whole list: good only when every value is.
        state = None
        if heads is not None and values:
            good = {word.casefold() for one in heads.good for word in (one, say(one))}
            bad = next((value for value in values if value.casefold() not in good), None)
            state = _state(heads, bad if bad is not None else values[0])
        header = ViewHeader(title=say(card.title) or "—", state=state)
    else:
        pairs = [(str(row[0]), row[1]) for row in result.rows if row[0] is not None]
        header = _header(card, pairs)
        blocks = _blocks(card, pairs)
    if result.has_more:
        blocks.append(
            NoticeBlock(text=say("Only the first {count} rows are on this card; the table holds the rest.", count=len(result.rows)))
        )
    view = DocumentView(header=header, blocks=blocks[:200])
    return RowCardsPage(items=[view], has_more=False, offset=0, refresh_seconds=result.refresh_seconds, single=True)


def _named(card_name: str, name: str) -> bool:
    """Whether a report's pair is the one a layout names, in English or worded."""
    return name in (card_name, say(card_name))


def _value_of(pairs: list[tuple[str, str | None]], wanted: str | None) -> str | None:
    if wanted is None:
        return None
    return next((value for name, value in pairs if _named(wanted, name) and value), None)


def _header(card: SheetCard, pairs: list[tuple[str, str | None]]) -> ViewHeader:
    title = _value_of(pairs, card.title_from) or say(card.title) or "—"
    subtitle = _value_of(pairs, card.subtitle_from)
    heads = next((state for state in card.states if state.heads), None)
    state = None
    if heads is not None:
        found = _value_of(pairs, heads.name)
        if found is not None:
            state = _state(heads, found)
    return ViewHeader(title=title[:200], subtitle=text(subtitle) if subtitle else None, state=state)


def _blocks(card: SheetCard, pairs: list[tuple[str, str | None]]) -> list[ViewBlock]:
    shown = {name for name in (card.title_from, card.subtitle_from) if name}
    fields = [
        # Under a group a dotted name loses what the group already says:
        # `server.redis_version` is "Redis version" under Server.
        (name, ViewField(label=_label(name.rpartition(".")[2] if card.groups and " " not in name else name), value=_value(card, name, value)))
        for name, value in pairs
        if not any(_named(one, name) for one in shown)
    ]
    if not card.groups:
        return list[ViewBlock](_chunks([field for _, field in fields]))
    blocks: list[ViewBlock] = []
    placed: set[str] = set()
    for group in card.groups:
        members: list[ViewField] = []
        for wanted in group.names:
            for name, field in fields:
                if _named(wanted, name) and name not in placed:
                    placed.add(name)
                    members.append(field)
        if members:
            blocks.append(SectionBlock(title=say(group.title), blocks=list(_chunks(members))))
    rest = [field for name, field in fields if name not in placed]
    if rest:
        blocks.append(SectionBlock(title=say(_OTHER), blocks=list(_chunks(rest))))
    return blocks


def _chunks(fields: list[ViewField]) -> list[FieldsBlock]:
    return [FieldsBlock(fields=fields[start : start + MAX_ROWS]) for start in range(0, len(fields), MAX_ROWS)]


def _label(name: str) -> str:
    # A name already in words — "Cluster id", worded by the report — keeps
    # them; a key such as `page_size` or `MemTotal` is made into words.
    return name[:200] if " " in name else label((name,))


def _value(card: SheetCard, name: str, value: str | None) -> ViewValue:
    if value is None or value in ("", "—"):
        return EmptyValue()
    state = next((one for one in card.states if _named(one.name, name)), None)
    if state is not None:
        return _state(state, value)
    kind = next((kind for wanted, kind in card.kinds if _named(wanted, name)), None)
    return _read(value, kind if kind is not None else _guessed(name, value))


def _state(state: SheetState, value: str) -> StateValue:
    if not state.good:
        return StateValue(word=value[:200], tone="neutral")
    # A source may word the value it compares, as an exchange words `normal`.
    good = value.casefold() in {word.casefold() for one in state.good for word in (one, say(one))}
    return StateValue(word=value[:200], tone="good" if good else state.otherwise)


# Words in a name that make a number a label rather than a count: a port or an
# id drawn with a thousands separator reads wrong, and 8.0 is a version.
_NOT_COUNTS = ("id", "port", "pid", "version", "year", "uid", "gid", "oid")


def _guessed(name: str, value: str) -> SheetKind:
    lowered = name.casefold()
    if lowered.endswith("bytes") and value.isdecimal():
        return "bytes"
    if _number(value) is not None:
        words = set(re.split(r"[^a-z]+", re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name).casefold()))
        return "text" if words & set(_NOT_COUNTS) else "number"
    if value.casefold() in _TRUE + _FALSE:
        return "boolean"
    if value.startswith("[") and value.endswith("]"):
        return "list"
    if _when(value) is not None:
        return "moment"
    return "text"


def _read(value: str, kind: SheetKind) -> ViewValue:
    number = _number(value)
    match kind:
        case "bytes" | "kibibytes" if number is not None and number >= 0:
            return BytesValue(value=int(number * (1024 if kind == "kibibytes" else 1)))
        case "number" if number is not None:
            return NumberValue(value=number)
        case "seconds" | "milliseconds" if number is not None and number >= 0:
            return DurationValue(seconds=number / (1000 if kind == "milliseconds" else 1))
        case "boolean" if value.casefold() in _TRUE + _FALSE:
            return BooleanValue(value=value.casefold() in _TRUE)
        case "moment":
            when = _when(value)
            if when is not None:
                return MomentValue(value=when)
        case "list":
            items = _list(value)
            if items is not None:
                return ListValue(items=items[:MAX_ROWS], omitted=max(len(items) - MAX_ROWS, 0)) if items else EmptyValue()
    return text(value)


def _number(value: str) -> float | None:
    # A version such as 8.0 or an id such as 007 is text, not a count.
    if not value or value != value.strip() or (len(value) > 1 and value.startswith("0") and not value.startswith("0.")):
        return None
    try:
        found = float(value)
    except ValueError:
        return None
    return found if found == found and abs(found) != float("inf") else None


def _when(value: str) -> datetime | None:
    try:
        found = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return found if found.tzinfo is not None else None


def _list(value: str) -> list[str] | None:
    try:
        found = json.loads(value)
    except ValueError:
        return None
    if not isinstance(found, list):
        return None
    return [item if isinstance(item, str) else json.dumps(item) for item in found]
