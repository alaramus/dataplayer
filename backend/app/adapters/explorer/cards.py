"""A JSON file's records read as cards, a page at a time (D535).

Which records a file holds is decided by its shape and nothing else: an array
of objects, an object holding exactly one array of objects, one object, or a
JSON Lines file whose every line is an object. Anything else is refused with
its reason rather than guessed at. The cards themselves are drawn by the rules
every page of documents is (D525), read as plain JSON, so a `$date` in
somebody's file stays a field called `$date`.
"""

from collections.abc import Callable, Iterator
from json import JSONDecodeError
from typing import Any

from app.adapters import jsontext
from app.adapters.content import CardsContent
from app.adapters.document_cards import plain_cards
from app.adapters.views import DocumentView
from app.core.translation import say


class _Refused(Exception):
    """Why these records cannot be drawn; the message is already worded."""


def json_cards(raw: bytes | None, ceiling: int, limit: int, offset: int) -> CardsContent:
    """A page of a whole JSON document's records; `raw` is None above `ceiling`."""
    try:
        records, found_in = _records(_parsed(raw, ceiling))
    except _Refused as refused:
        return _refusal(str(refused))
    page = records[offset : offset + limit]
    # A card with no title of its own is called by its place in the file.
    drawn = _drawn(page, lambda index: say("Record {number}", number=offset + index + 1))
    if isinstance(drawn, CardsContent):
        return drawn
    return CardsContent(
        items=drawn,
        has_more=offset + len(page) < len(records),
        offset=offset,
        total=len(records),
        found_in=found_in,
    )


def json_lines_cards(
    lines: Iterator[tuple[int, bytes, bool]],
    line_ceiling: int,
    page_ceiling: int,
    limit: int,
    offset: int,
) -> CardsContent:
    """A page of a JSON Lines file, one card a line.

    Only the page's own lines are read, as the JSON lines viewer reads them,
    so a bad line further on is found on the page that holds it.
    """
    records: list[dict[str, Any]] = []
    numbers: list[int] = []
    seen = 0
    page_bytes = 0
    has_more = False
    try:
        for line_number, raw, truncated in lines:
            if not raw.strip():
                continue
            if seen < offset:
                seen += 1
                continue
            if len(records) == limit or (records and page_bytes + len(raw) > page_ceiling):
                has_more = True
                break
            records.append(_line_record(line_number, raw, truncated, line_ceiling))
            numbers.append(line_number)
            page_bytes += len(raw)
            seen += 1
    except _Refused as refused:
        return _refusal(str(refused))
    drawn = _drawn(records, lambda index: say("Line {line}", line=numbers[index]))
    if isinstance(drawn, CardsContent):
        return drawn
    return CardsContent(
        items=drawn,
        has_more=has_more,
        offset=offset,
    )


def _refusal(reason: str) -> CardsContent:
    return CardsContent(items=[], has_more=False, offset=0, refusal=reason)


def _drawn(
    records: list[dict[str, Any]], fallback: Callable[[int], str]
) -> list[DocumentView] | CardsContent:
    """The cards, or the refusal of a record nested past what can be walked."""
    try:
        return plain_cards(records, fallback)
    except RecursionError:
        return _refusal(say("This JSON document is too deeply nested to show safely."))


def _parsed(raw: bytes | None, ceiling: int) -> Any:
    if raw is None:
        raise _Refused(
            say(
                "The file is larger than {megabytes} MB, the most read as one JSON document.",
                megabytes=ceiling // (1024 * 1024),
            )
        )
    try:
        return jsontext.load(raw.decode("utf-8"))
    except UnicodeDecodeError as exc:
        raise _Refused(say("This file is not valid UTF-8 at byte {byte}.", byte=exc.start + 1)) from exc
    except JSONDecodeError as exc:
        raise _Refused(
            say(
                "This file is not valid JSON ({problem}, line {line} column {column}).",
                problem=exc.msg,
                line=exc.lineno,
                column=exc.colno,
            )
        ) from exc
    except jsontext.NonStandardJson as exc:
        raise _Refused(say("This file is not valid JSON ({problem}).", problem=exc)) from exc
    except RecursionError as exc:
        raise _Refused(say("This JSON document is too deeply nested to show safely.")) from exc


def _records(value: Any) -> tuple[list[dict[str, Any]], str | None]:
    """The records a document holds, and the key they were found under."""
    if isinstance(value, list):
        return _objects(value), None
    if not isinstance(value, dict):
        raise _Refused(say("The file holds a single value, not an object."))
    found = [key for key, item in value.items() if _is_array_of_objects(item)]
    if len(found) > 1:
        raise _Refused(
            say(
                "The object holds several arrays of objects ({names}), and none of them is the obvious one.",
                names=", ".join(found[:5]) + ("…" if len(found) > 5 else ""),
            )
        )
    if found:
        return list(value[found[0]]), found[0]
    return [value], None


def _is_array_of_objects(value: Any) -> bool:
    return isinstance(value, list) and bool(value) and all(isinstance(item, dict) for item in value)


def _objects(items: list[Any]) -> list[dict[str, Any]]:
    """An array at the top: all objects, or refused by the first that is not.

    An empty array is an array of no records, said as such rather than refused.
    """
    if items and not any(isinstance(item, dict) for item in items):
        raise _Refused(say("The array holds values, not objects."))
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            raise _Refused(
                say(
                    "The array mixes objects with other values: item {number} is not an object.",
                    number=index + 1,
                )
            )
    return items


def _line_record(line_number: int, raw: bytes, truncated: bool, ceiling: int) -> dict[str, Any]:
    if truncated:
        raise _Refused(
            say(
                "Line {line} is larger than {megabytes} MB and was not parsed.",
                line=line_number,
                megabytes=ceiling // (1024 * 1024),
            )
        )
    try:
        value = jsontext.load(raw.decode("utf-8"))
    except UnicodeDecodeError as exc:
        raise _Refused(
            say("Line {line} is not valid UTF-8 at byte {byte}.", line=line_number, byte=exc.start + 1)
        ) from exc
    except JSONDecodeError as exc:
        raise _Refused(
            say(
                "Line {line} is not valid JSON ({problem}, column {column}).",
                line=line_number,
                problem=exc.msg,
                column=exc.colno,
            )
        ) from exc
    except jsontext.NonStandardJson as exc:
        raise _Refused(
            say("Line {line} is not valid JSON ({problem}).", line=line_number, problem=exc)
        ) from exc
    except RecursionError as exc:
        raise _Refused(say("Line {line} is too deeply nested to show safely.", line=line_number)) from exc
    if not isinstance(value, dict):
        raise _Refused(say("Line {line} is not an object.", line=line_number))
    return value
