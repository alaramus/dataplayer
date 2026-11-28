"""BigQuery's types and values as the grid reads them (D483).

`tables.get` names a type in the legacy spelling (`INTEGER`, `FLOAT`,
`BOOLEAN`, `RECORD`) and says an array by `mode: REPEATED` (checked); both
are written here in GoogleSQL's words. Every scalar arrives as a string,
a TIMESTAMP as microseconds when `useInt64Timestamp` is asked, a STRUCT as
`{"f": [...]}` and an ARRAY as a list of `{"v": ...}`.
"""

import json
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from decimal import Decimal, InvalidOperation
from typing import Any

from app.adapters.fetch import FilterOp
from app.adapters.relation import ColumnType, TypeCategory

_LEGACY = {"INTEGER": "INT64", "FLOAT": "FLOAT64", "BOOLEAN": "BOOL", "RECORD": "STRUCT"}

_CATEGORIES: dict[str, TypeCategory] = {
    "INT64": "number",
    "NUMERIC": "number",
    "BIGNUMERIC": "number",
    "FLOAT64": "number",
    "BOOL": "boolean",
    "STRING": "string",
    "BYTES": "binary",
    "DATE": "datetime",
    "DATETIME": "datetime",
    "TIMESTAMP": "datetime",
    "TIME": "string",
    "INTERVAL": "other",
    "RANGE": "range",
    "GEOGRAPHY": "geometric",
    # Opened as a tree, as a document's JSON is (D295).
    "JSON": "json",
    "STRUCT": "json",
}

_NUMBERS = frozenset({"INT64", "NUMERIC", "BIGNUMERIC", "FLOAT64"})
_MOMENTS = frozenset({"DATE", "DATETIME", "TIMESTAMP", "TIME"})
# What GoogleSQL can order and compare; STRUCT, ARRAY, JSON and GEOGRAPHY it
# refuses to order, and so does the grid.
_ORDERED = _NUMBERS | _MOMENTS | {"STRING", "BOOL", "BYTES"}
_NUMBER_TEXT = re.compile(r"-?\d+(\.\d+)?([eE][-+]?\d+)?")


def base_type(field: dict[str, Any]) -> str:
    name = str(field.get("type") or "STRING").upper()
    return _LEGACY.get(name, name)


def is_array(field: dict[str, Any]) -> bool:
    return str(field.get("mode") or "").upper() == "REPEATED"


def sql_of(field: dict[str, Any], *, element: bool = False) -> str:
    """A column's type as GoogleSQL writes it in DDL."""
    name = base_type(field)
    if name == "STRUCT":
        inner = ", ".join(
            f"{quoted(str(one.get('name')))} {sql_of(one)}" for one in field.get("fields") or []
        )
        text = f"STRUCT<{inner}>"
    elif name == "RANGE":
        text = f"RANGE<{(field.get('rangeElementType') or {}).get('type') or 'DATE'}>"
    elif name in ("NUMERIC", "BIGNUMERIC") and field.get("precision"):
        scale = field.get("scale")
        text = f"{name}({field['precision']}{f', {scale}' if scale is not None else ''})"
    elif name in ("STRING", "BYTES") and field.get("maxLength"):
        text = f"{name}({field['maxLength']})"
    else:
        text = name
    return f"ARRAY<{text}>" if is_array(field) and not element else text


def quoted(name: str) -> str:
    """An identifier in backticks, a backtick and a backslash escaped."""
    return "`" + name.replace("\\", "\\\\").replace("`", "\\`") + "`"


def column_type(field: dict[str, Any]) -> ColumnType:
    name = base_type(field)
    if is_array(field):
        return ColumnType(
            sql=sql_of(field),
            category="json",
            element=ColumnType(sql=sql_of(field, element=True), category=_CATEGORIES.get(name, "other")),
            dimensions=1,
        )
    return ColumnType(sql=sql_of(field), category=_CATEGORIES.get(name, "other"))


@dataclass(frozen=True)
class ColumnFacts:
    """What the grid may do with a column (D483)."""

    sortable: bool
    operators: list[FilterOp]


def column_facts(field: dict[str, Any]) -> ColumnFacts:
    name = base_type(field)
    if is_array(field):
        return ColumnFacts(sortable=False, operators=[])
    operators: list[FilterOp] = []
    if name in _NUMBERS or name in _MOMENTS or name == "STRING":
        operators += ["eq", "ne", "in", "gt", "gte", "lt", "lte"]
    elif name == "BOOL":
        operators += ["eq", "ne"]
    if name == "STRING":
        operators += ["contains", "starts_with"]
    if name in _CATEGORIES and name not in ("STRUCT",):
        operators += ["is_null", "is_not_null"]
    return ColumnFacts(sortable=name in _ORDERED, operators=operators)


def parameter_of(field: dict[str, Any], value: str) -> tuple[str, str]:
    """A filter's value as a named parameter: (type, text). Raises ValueError."""
    name = base_type(field)
    if name in _NUMBERS:
        try:
            number = Decimal(value)
        except InvalidOperation:
            raise ValueError from None
        if not number.is_finite() or (name == "INT64" and number != number.to_integral_value()):
            raise ValueError
        return name, value.strip()
    if name == "BOOL":
        lowered = value.strip().lower()
        if lowered not in ("true", "false"):
            raise ValueError
        return name, lowered
    if name == "DATE":
        return name, date.fromisoformat(value.strip()).isoformat()
    if name == "DATETIME":
        moment = datetime.fromisoformat(value.strip())
        if moment.tzinfo is not None:
            raise ValueError
        return name, moment.isoformat(sep=" ")
    if name == "TIMESTAMP":
        # A moment with no offset is UTC, as every moment is shown.
        moment = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=UTC)
        return name, moment.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S.%f+00:00")
    if name == "TIME":
        return name, time.fromisoformat(value.strip()).isoformat()
    if name == "STRING":
        return name, value
    raise ValueError


def _instant(text: str) -> str:
    """Microseconds since the epoch, or seconds with a fraction (the emulator
    when it was not asked for microseconds), as an ISO instant in UTC."""
    if "." in text or "e" in text.lower():
        micros = int(Decimal(text) * 1_000_000)
    else:
        micros = int(text)
    seconds, rest = divmod(micros, 1_000_000)
    moment = datetime.fromtimestamp(seconds, UTC).replace(microsecond=rest)
    return moment.isoformat().replace("+00:00", "Z")


def _json(field: dict[str, Any], value: Any, *, element: bool = False) -> str:
    """A value inside a STRUCT or an ARRAY as JSON text, numbers as written."""
    if value is None:
        return "null"
    if is_array(field) and not element:
        if isinstance(value, str):
            # The emulator writes an array as JSON text (D489).
            return value
        items = [item.get("v") if isinstance(item, dict) else item for item in value or []]
        return "[" + ",".join(_json(field, item, element=True) for item in items) + "]"
    name = base_type(field)
    if name == "STRUCT":
        cells = value.get("f") if isinstance(value, dict) else None
        members = field.get("fields") or []
        parts = [
            f"{json.dumps(str(member.get('name')))}:{_json(member, (cell or {}).get('v'))}"
            for member, cell in zip(members, cells or [], strict=False)
        ]
        return "{" + ",".join(parts) + "}"
    text = str(value)
    if name in _NUMBERS and _NUMBER_TEXT.fullmatch(text):
        return text
    if name == "BOOL":
        return "true" if text == "true" else "false"
    if name == "JSON":
        return text
    if name == "TIMESTAMP":
        return json.dumps(_instant(text))
    return json.dumps(text)


def cell(field: dict[str, Any], value: Any) -> str | None:
    """One value as the grid shows it (D483)."""
    if value is None:
        return None
    if is_array(field) or base_type(field) == "STRUCT":
        return _json(field, value)
    text = str(value)
    if base_type(field) == "TIMESTAMP":
        return _instant(text)
    return text


def cells(schema: list[dict[str, Any]], row: dict[str, Any]) -> list[str | None]:
    found = row.get("f") or []
    return [
        cell(field, (found[index] or {}).get("v") if index < len(found) else None)
        for index, field in enumerate(schema)
    ]
