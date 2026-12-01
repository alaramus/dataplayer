"""Spanner's types and values as the grid reads and writes them (D529).

A column's type is `SPANNER_TYPE` as `INFORMATION_SCHEMA.COLUMNS` says it, in
the database's dialect: `STRING(1024)`, `ARRAY<INT64>` in GoogleSQL,
`character varying(1024)`, `bigint[]` in PostgreSQL (checked). A value
crosses as JSON both ways (checked): INT64 and NUMERIC as strings, a float as
a number or `"NaN"`/`"Infinity"`, BYTES as base64, a moment as text in UTC, an
ARRAY as a list, JSON as its text. A cell is text, numbers as written.
"""

import base64
import binascii
import json
import math
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from app.adapters import jsontext
from app.adapters.fetch import FilterOp
from app.adapters.relation import ColumnType, TypeCategory

# Spanner's type codes by the words each dialect writes a type in.
_CODES: dict[str, str] = {
    "INT64": "INT64",
    "FLOAT64": "FLOAT64",
    "FLOAT32": "FLOAT32",
    "NUMERIC": "NUMERIC",
    "BOOL": "BOOL",
    "STRING": "STRING",
    "BYTES": "BYTES",
    "DATE": "DATE",
    "TIMESTAMP": "TIMESTAMP",
    "JSON": "JSON",
    "UUID": "UUID",
    "INTERVAL": "INTERVAL",
    "TOKENLIST": "TOKENLIST",
    "bigint": "INT64",
    "int8": "INT64",
    "double precision": "FLOAT64",
    "float8": "FLOAT64",
    "real": "FLOAT32",
    "float4": "FLOAT32",
    "numeric": "NUMERIC",
    "boolean": "BOOL",
    "bool": "BOOL",
    "character varying": "STRING",
    "varchar": "STRING",
    "text": "STRING",
    "bytea": "BYTES",
    "date": "DATE",
    "timestamp with time zone": "TIMESTAMP",
    "timestamptz": "TIMESTAMP",
    "jsonb": "JSON",
    "uuid": "UUID",
    "interval": "INTERVAL",
    "spanner.commit_timestamp": "TIMESTAMP",
    "spanner.tokenlist": "TOKENLIST",
    "oid": "INT64",
}

_CATEGORIES: dict[str, TypeCategory] = {
    "INT64": "number",
    "FLOAT64": "number",
    "FLOAT32": "number",
    "NUMERIC": "number",
    "BOOL": "boolean",
    "STRING": "string",
    "BYTES": "binary",
    "DATE": "datetime",
    "TIMESTAMP": "datetime",
    "JSON": "json",
    "UUID": "uuid",
    "INTERVAL": "string",
    "STRUCT": "json",
    "PROTO": "binary",
    "ENUM": "number",
}

_NUMBERS = frozenset({"INT64", "FLOAT64", "FLOAT32", "NUMERIC"})
_FLOATS = frozenset({"FLOAT64", "FLOAT32"})
_ORDERED = _NUMBERS | {"STRING", "BOOL", "BYTES", "DATE", "TIMESTAMP", "UUID"}
_LENGTH = re.compile(r"\((\d+|MAX)\)")
_INTEGER = re.compile(r"[-+]?\d+")
_SPECIAL_FLOATS = {"nan": "NaN", "infinity": "Infinity", "+infinity": "Infinity", "-infinity": "-Infinity", "inf": "Infinity", "-inf": "-Infinity"}


@dataclass(frozen=True)
class SpannerType:
    """A column's type: its code, the element's for an ARRAY, the text it is written as."""

    code: str
    sql: str
    element: SpannerType | None = None
    length: int | None = None
    postgres: bool = False

    @property
    def json(self) -> dict[str, Any]:
        """The type as `paramTypes` and a result's metadata write it (checked)."""
        if self.element is not None:
            return {"code": "ARRAY", "arrayElementType": self.element.json}
        found: dict[str, Any] = {"code": self.code}
        if self.postgres and self.code == "NUMERIC":
            found["typeAnnotation"] = "PG_NUMERIC"
        if self.postgres and self.code == "JSON":
            found["typeAnnotation"] = "PG_JSONB"
        return found

    @property
    def readable(self) -> bool:
        """Whether a SELECT may name it: a TOKENLIST is for search indexes only."""
        return self.code != "TOKENLIST" and (self.element is None or self.element.readable)


def parse_type(text: str, *, postgres: bool) -> SpannerType:
    """`SPANNER_TYPE`'s text as a type."""
    text = text.strip()
    if postgres:
        if text.endswith("[]"):
            element = parse_type(text[:-2], postgres=True)
            return SpannerType("ARRAY", text, element=element, postgres=True)
        base = _LENGTH.sub("", text).strip()
        length = _LENGTH.search(text)
        return SpannerType(
            _CODES.get(base, "OTHER"),
            text,
            length=int(length.group(1)) if length and length.group(1) != "MAX" else None,
            postgres=True,
        )
    if text.startswith("ARRAY<") and text.endswith(">"):
        element = parse_type(text[6:-1], postgres=False)
        return SpannerType("ARRAY", text, element=element)
    head = text.split("<", 1)[0].split("(", 1)[0].strip()
    length = _LENGTH.search(text)
    code = _CODES.get(head, head if head in ("PROTO", "ENUM") else "OTHER")
    return SpannerType(code, text, length=int(length.group(1)) if length and length.group(1) != "MAX" else None)


def column_type(found: SpannerType) -> ColumnType:
    if found.element is not None:
        return ColumnType(
            sql=found.sql,
            category="array",
            element=ColumnType(sql=found.element.sql, category=_CATEGORIES.get(found.element.code, "other")),
            dimensions=1,
        )
    return ColumnType(sql=found.sql, category=_CATEGORIES.get(found.code, "other"), length=found.length)


@dataclass(frozen=True)
class ColumnFacts:
    sortable: bool
    operators: list[FilterOp]


def column_facts(found: SpannerType) -> ColumnFacts:
    if found.element is not None or not found.readable:
        return ColumnFacts(sortable=False, operators=["is_null", "is_not_null"])
    operators: list[FilterOp] = []
    code = found.code
    if code in _NUMBERS or code in ("STRING", "DATE", "TIMESTAMP", "UUID"):
        operators += ["eq", "ne", "in", "gt", "gte", "lt", "lte"]
    elif code in ("BOOL", "BYTES"):
        operators += ["eq", "ne"]
    if code == "STRING":
        operators += ["contains", "starts_with"]
    operators += ["is_null", "is_not_null"]
    return ColumnFacts(sortable=code in _ORDERED, operators=operators)


# --- values arriving ----------------------------------------------------------


def _number_text(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        if math.isnan(value):
            return "NaN"
        if math.isinf(value):
            return "Infinity" if value > 0 else "-Infinity"
        # Python writes 4.0 as "4.0"; Spanner sends a whole float as 4 (checked).
        return repr(value) if not value.is_integer() or abs(value) >= 1e16 else str(int(value))
    return str(value)


def _as_json(type_: dict[str, Any], value: Any) -> str:
    """A value inside an ARRAY or a STRUCT as JSON text, numbers as written."""
    if value is None:
        return "null"
    code = str(type_.get("code") or "")
    if code == "ARRAY":
        element = type_.get("arrayElementType") or {}
        return "[" + ",".join(_as_json(element, item) for item in value or []) + "]"
    if code == "STRUCT":
        fields = (type_.get("structType") or {}).get("fields") or []
        parts = [
            f"{json.dumps(str(member.get('name') or ''))}:{_as_json(member.get('type') or {}, item)}"
            for member, item in zip(fields, value or [], strict=False)
        ]
        return "{" + ",".join(parts) + "}"
    if code in _NUMBERS:
        text = _number_text(value)
        return text if text not in ("NaN", "Infinity", "-Infinity") else json.dumps(text)
    if code == "BOOL":
        return "true" if value else "false"
    if code == "JSON":
        return str(value)
    if code == "BYTES":
        return json.dumps(_hex(str(value)))
    return json.dumps(str(value))


def _hex(text: str) -> str:
    return "0x" + base64.b64decode(text).hex().upper()


def cell(type_: dict[str, Any], value: Any) -> str | None:
    """One value of a row as the grid shows it (D529)."""
    if value is None:
        return None
    code = str(type_.get("code") or "")
    if code in ("ARRAY", "STRUCT"):
        return _as_json(type_, value)
    if code in _NUMBERS:
        return _number_text(value)
    if code == "BOOL":
        return "true" if value else "false"
    if code == "BYTES":
        return _hex(str(value))
    if code == "JSON":
        return jsontext.compact(str(value))
    return str(value)


def cells(fields: list[dict[str, Any]], row: list[Any]) -> list[str | None]:
    return [
        cell((field.get("type") or {}), row[index] if index < len(row) else None)
        for index, field in enumerate(fields)
    ]


# --- values going back ----------------------------------------------------------


def _instant(text: str) -> str:
    """A moment as Spanner's RFC 3339 in UTC; one with no offset is UTC, as every
    moment is shown. Nine digits of a fraction are kept when already in UTC."""
    text = text.strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,9})?Z", text):
        return text
    moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _bytes(text: str) -> str:
    text = text.strip()
    if text.lower().startswith("0x") or text.startswith("\\x"):
        try:
            raw = bytes.fromhex(text[2:])
        except ValueError:
            raise ValueError from None
        return base64.b64encode(raw).decode()
    try:
        return base64.b64encode(base64.b64decode(text, validate=True)).decode()
    except (binascii.Error, ValueError):
        raise ValueError from None


def _scalar(found: SpannerType, value: Any) -> Any:
    """A JSON-decoded or typed value as Spanner reads it. Raises ValueError."""
    if value is None:
        return None
    code = found.code
    text = value if isinstance(value, str) else json.dumps(value) if not isinstance(value, bool) else str(value).lower()
    if code == "INT64":
        if isinstance(value, float) or _INTEGER.fullmatch(text.strip()) is None:
            raise ValueError
        number = int(text)
        if not -(2**63) <= number < 2**63:
            raise ValueError
        return str(number)
    if code in _FLOATS:
        special = _SPECIAL_FLOATS.get(text.strip().lower())
        if special:
            return special
        try:
            return float(text)
        except ValueError:
            raise ValueError from None
    if code == "NUMERIC":
        special = _SPECIAL_FLOATS.get(text.strip().lower())
        if special == "NaN" and found.postgres:
            return "NaN"
        try:
            decimal = Decimal(text.strip())
        except InvalidOperation:
            raise ValueError from None
        if not decimal.is_finite():
            raise ValueError
        return text.strip()
    if code == "BOOL":
        lowered = text.strip().lower()
        if lowered not in ("true", "false"):
            raise ValueError
        return lowered == "true"
    if code == "BYTES":
        return _bytes(text)
    if code == "DATE":
        return date.fromisoformat(text.strip()).isoformat()
    if code == "TIMESTAMP":
        if text.strip().lower() == "spanner.commit_timestamp()":
            return "spanner.commit_timestamp()"
        return _instant(text)
    if code == "JSON":
        try:
            json.loads(text)
        except ValueError:
            raise ValueError from None
        return text if isinstance(value, str) else json.dumps(value)
    if code == "UUID":
        return str(uuid.UUID(text.strip()))
    if code in ("STRING", "INTERVAL"):
        return text if isinstance(value, str) else json.dumps(value)
    raise ValueError


def value_of(found: SpannerType, text: str | None) -> Any:
    """A value as a person wrote it in the grid, as the JSON Spanner reads.

    An ARRAY is written as JSON. Raises ValueError for what its type cannot hold.
    """
    if text is None:
        return None
    if found.element is not None:
        try:
            items = json.loads(text)
        except ValueError:
            raise ValueError from None
        if not isinstance(items, list):
            raise ValueError
        return [_scalar(found.element, item) for item in items]
    return _scalar(found, text)
