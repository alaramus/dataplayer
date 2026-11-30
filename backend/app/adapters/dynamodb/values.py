"""An item's attribute values as text, and text read back as values (D512).

DynamoDB types every value: `S`, `N`, `B`, `BOOL`, `NULL`, the sets `SS`,
`NS` and `BS`, the list `L` and the map `M`. A scalar crosses as its text
(D23): a number as DynamoDB keeps its digits, never through a float, bytes as
base64 as AWS's console shows them. A set, a list and a map cross as JSON: a
number in it is its digits, bytes are base64 and a set is an array. That loses
what a list or map held as a set or as bytes, so such a value is not written
back from its text (`plain_only`).

Values here are the low-level client's: `{"S": "text"}`, never boto3's
deserialized Python, which turns every number into a Decimal and a set into a
Python set without order.
"""

import base64
import binascii
import json
from collections.abc import Mapping
from decimal import Decimal, InvalidOperation
from typing import Any, Literal, cast

from app.adapters.fetch import FilterOp
from app.adapters.relation import ColumnType, TypeCategory

# A type DynamoDB names, or `mixed` where the items of a sample disagree.
Tag = Literal["S", "N", "B", "BOOL", "NULL", "SS", "NS", "BS", "L", "M", "mixed"]
TAGS: tuple[Tag, ...] = ("S", "N", "B", "BOOL", "NULL", "SS", "NS", "BS", "L", "M")
# What a key, a set's element and an index key may be.
KEY_TAGS: tuple[Tag, ...] = ("S", "N", "B")

type Attribute = dict[str, Any]

_SPELLED: dict[Tag, tuple[str, TypeCategory]] = {
    "S": ("String", "string"),
    "N": ("Number", "number"),
    "B": ("Binary", "binary"),
    "BOOL": ("Boolean", "boolean"),
    "NULL": ("Null", "other"),
    "SS": ("String Set", "array"),
    "NS": ("Number Set", "array"),
    "BS": ("Binary Set", "array"),
    "L": ("List", "json"),
    "M": ("Map", "json"),
    "mixed": ("Mixed", "other"),
}

_EVERY: list[FilterOp] = ["is_null", "is_not_null"]
_ORDERED: list[FilterOp] = ["eq", "ne", "gt", "gte", "lt", "lte", "in", *_EVERY]
_OPERATORS: dict[Tag, list[FilterOp]] = {
    "S": [*_ORDERED[:-2], "contains", "starts_with", *_EVERY],
    "N": _ORDERED,
    "B": ["eq", "ne", "in", *_EVERY],
    "BOOL": ["eq", "ne", *_EVERY],
    "NULL": _EVERY,
    # An element the set holds.
    "SS": ["contains", *_EVERY],
    "NS": ["contains", *_EVERY],
    "BS": ["contains", *_EVERY],
    "L": _EVERY,
    "M": _EVERY,
    "mixed": _EVERY,
}

# DynamoDB keeps 38 digits of precision, from 1e-130 to below 1e126.
_DIGITS = 38


def tag_of(value: Mapping[str, Any]) -> Tag | None:
    for tag in TAGS:
        if tag in value:
            return tag
    return None


def column_type(tag: Tag | None) -> ColumnType:
    spelled, category = _SPELLED[tag or "mixed"]
    return ColumnType(sql=spelled, category=category)


def operators(tag: Tag) -> list[FilterOp]:
    return list(_OPERATORS[tag])


def _b64(raw: Any) -> str:
    return base64.b64encode(bytes(raw)).decode()


def plain(value: Mapping[str, Any]) -> Any:
    """A value as JSON would hold it: numbers as their digits, unmarked."""
    tag = tag_of(value)
    match tag:
        case "S":
            return str(value["S"])
        case "N":
            return _Digits(str(value["N"]))
        case "B":
            return _b64(value["B"])
        case "BOOL":
            return bool(value["BOOL"])
        case "NULL" | None:
            return None
        case "SS":
            return [str(item) for item in value["SS"]]
        case "NS":
            return [_Digits(str(item)) for item in value["NS"]]
        case "BS":
            return [_b64(item) for item in value["BS"]]
        case "L":
            return [plain(item) for item in value["L"]]
        case "M":
            return {str(name): plain(item) for name, item in value["M"].items()}
        case "mixed":
            raise AssertionError("a value has one type")


class _Digits(str):
    """A number's digits, written into JSON without quotes."""


def _json(value: Any) -> str:
    """JSON with numbers as their own digits, never through a float."""
    if isinstance(value, _Digits):
        return str(value)
    if isinstance(value, list):
        return "[" + ", ".join(_json(item) for item in value) + "]"
    if isinstance(value, dict):
        return "{" + ", ".join(f"{json.dumps(name, ensure_ascii=False)}: {_json(item)}" for name, item in value.items()) + "}"
    return json.dumps(value, ensure_ascii=False)


def read_cell(value: Mapping[str, Any] | None) -> str | None:
    """What a cell shows of an attribute; an absent one and NULL are empty."""
    if value is None:
        return None
    tag = tag_of(value)
    if tag in (None, "NULL"):
        return None
    if tag == "BOOL":
        return "true" if value["BOOL"] else "false"
    shown = plain(value)
    return shown if isinstance(shown, str) and tag in ("S", "N", "B") else _json(shown)


def plain_only(value: Mapping[str, Any]) -> bool:
    """Whether a list or map holds nothing JSON would not give back: no set
    and no bytes inside. A scalar and a set at the top are always so."""
    tag = tag_of(value)
    if tag == "L":
        return all(_inside_plain(item) for item in value["L"])
    if tag == "M":
        return all(_inside_plain(item) for item in value["M"].values())
    return True


def _inside_plain(value: Mapping[str, Any]) -> bool:
    tag = tag_of(value)
    if tag in ("B", "SS", "NS", "BS"):
        return False
    return plain_only(value)


def number(text: str) -> str:
    """A number as DynamoDB takes it, or ValueError."""
    try:
        found = Decimal(text.strip())
    except InvalidOperation:
        raise ValueError(text) from None
    if not found.is_finite():
        raise ValueError(text)
    if found != 0:
        # Not `normalize()`, which rounds to the context's 28 digits first.
        parts = found.as_tuple()
        digits = list(parts.digits)
        exponent = int(parts.exponent)
        while digits and digits[-1] == 0:
            digits.pop()
            exponent += 1
        while digits and digits[0] == 0:
            digits.pop(0)
        if len(digits) > _DIGITS or not -130 <= exponent + len(digits) - 1 < 126:
            raise ValueError(text)
    return text.strip()


def _bytes(text: str) -> bytes:
    try:
        return base64.b64decode(text.strip(), validate=True)
    except (binascii.Error, ValueError):
        raise ValueError(text) from None


def _loaded(text: str) -> Any:
    return json.loads(text, parse_float=_Digits, parse_int=_Digits)


def attribute(value: Any) -> Attribute:
    """A JSON value as DynamoDB's: an array a list, an object a map."""
    if value is None:
        return {"NULL": True}
    if isinstance(value, bool):
        return {"BOOL": value}
    if isinstance(value, _Digits):
        return {"N": number(value)}
    if isinstance(value, str):
        return {"S": value}
    if isinstance(value, list):
        return {"L": [attribute(item) for item in value]}
    if isinstance(value, dict):
        return {"M": {str(name): attribute(item) for name, item in value.items()}}
    raise ValueError(value)


def _set(text: str, element: Tag) -> list[Any]:
    loaded = _loaded(text)
    if not isinstance(loaded, list) or not loaded:
        raise ValueError(text)
    if element == "N":
        found: list[Any] = [number(str(item)) for item in loaded]
    elif not all(isinstance(item, str) and not isinstance(item, _Digits) for item in loaded):
        raise ValueError(text)
    elif element == "B":
        found = [_bytes(item) for item in loaded]
    else:
        found = list(loaded)
    if len({str(item) for item in found}) != len(found):
        raise ValueError(text)
    return found


def parsed(text: str, tag: Tag) -> Attribute:
    """Text typed into a cell or a filter, as a value of the attribute's type.

    A mixed attribute takes the text as a string: guessing a number from
    digits would store `007` as 7.
    """
    match tag:
        case "S" | "mixed":
            return {"S": text}
        case "N":
            return {"N": number(text)}
        case "B":
            return {"B": _bytes(text)}
        case "BOOL":
            lowered = text.strip().lower()
            if lowered not in ("true", "false"):
                raise ValueError(text)
            return {"BOOL": lowered == "true"}
        case "NULL":
            return {"NULL": True}
        case "SS":
            return {"SS": _set(text, "S")}
        case "NS":
            return {"NS": _set(text, "N")}
        case "BS":
            return {"BS": _set(text, "B")}
        case "L":
            loaded = _loaded(text)
            if not isinstance(loaded, list):
                raise ValueError(text)
            return attribute(loaded)
        case "M":
            loaded = _loaded(text)
            if not isinstance(loaded, dict):
                raise ValueError(text)
            return attribute(loaded)


def element(text: str, tag: Tag) -> Attribute:
    """An element a set holds, for `contains`."""
    inner = cast(Tag, {"SS": "S", "NS": "N", "BS": "B"}.get(tag, "S"))
    return parsed(text, inner)


def typed_json(value: Mapping[str, Any]) -> Any:
    """A value as DynamoDB's own JSON, bytes as base64, sets sorted: a
    handle's key and what a digest reads."""
    tag = tag_of(value)
    match tag:
        case "B":
            return {"B": _b64(value["B"])}
        case "BS":
            return {"BS": sorted(_b64(item) for item in value["BS"])}
        case "SS" | "NS":
            # A set has no order; sorted, the same set reads the same.
            return {tag: sorted(str(item) for item in value[tag])}
        case "L":
            return {"L": [typed_json(item) for item in value["L"]]}
        case "M":
            return {"M": {str(name): typed_json(item) for name, item in value["M"].items()}}
        case _:
            return dict(value)


def from_typed_json(value: Any) -> Attribute:
    """DynamoDB's JSON back as a value; ValueError for anything else."""
    if not isinstance(value, dict) or len(value) != 1:
        raise ValueError(value)
    tag, inner = next(iter(value.items()))
    if tag == "S" and isinstance(inner, str):
        return {"S": inner}
    if tag == "N" and isinstance(inner, str):
        return {"N": number(inner)}
    if tag == "B" and isinstance(inner, str):
        return {"B": _bytes(inner)}
    if tag == "BOOL" and isinstance(inner, bool):
        return {"BOOL": inner}
    if tag == "NULL" and inner is True:
        return {"NULL": True}
    # A set holds at least one element, each once; DynamoDB refuses less.
    if tag in ("SS", "NS", "BS") and (not isinstance(inner, list) or not inner or len(set(map(str, inner))) != len(inner)):
        raise ValueError(value)
    if tag == "SS" and all(isinstance(item, str) for item in inner):
        return {"SS": list(inner)}
    if tag == "NS" and all(isinstance(item, str) for item in inner):
        return {"NS": [number(item) for item in inner]}
    if tag == "BS" and all(isinstance(item, str) for item in inner):
        return {"BS": [_bytes(item) for item in inner]}
    if tag == "L" and isinstance(inner, list):
        return {"L": [from_typed_json(item) for item in inner]}
    if tag == "M" and isinstance(inner, dict):
        return {"M": {str(name): from_typed_json(item) for name, item in inner.items()}}
    raise ValueError(value)


def canonical(item: Mapping[str, Mapping[str, Any]]) -> str:
    """An item as one string, its attributes in name order: what a digest reads."""
    return json.dumps(
        {name: typed_json(value) for name, value in item.items()},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )


def item_json(item: Mapping[str, Mapping[str, Any]]) -> str:
    """An item as plain JSON, for a reader and an export."""
    return _json({name: plain(value) for name, value in item.items()})
