"""Arrow types and Arrow values, as this source renders them.

Two readers arrive here. A Parquet file states its schema in Arrow already
(D51), and the query engine hands its results over the same way (D78), so what
a column is called, what category it belongs to and how one of its values is
spelled is decided once rather than once per reader — the same value seen
through a grid and through a query would otherwise differ in nothing but which
code path read it.

Rendering is D23's: a cell crosses as canonical text.
"""

import json
import uuid
from collections.abc import Callable
from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation
from typing import Any

lazy import pyarrow as pa
lazy import pyarrow.types as types

from app.adapters.cells import encode_cell
from app.adapters.relation import ColumnType, TypeCategory


def column_type(arrow_type: Any, sql: str | None = None) -> ColumnType:
    """What a column is, in the reader's own spelling and in categories.

    `sql` is there for the engine: Arrow flattens `JSON`, `UUID` and an
    enumeration into a string, and the engine knows the name it gave the
    column. A reader with nothing more to say passes nothing and gets Arrow's
    own spelling.
    """
    return ColumnType(
        sql=sql or str(arrow_type), category=category(arrow_type, sql)
    )


def category(arrow_type: Any, sql: str | None = None) -> TypeCategory:
    """What the values of this type mean.

    The two named spellings come first because Arrow cannot tell them from a
    string: both travel as text and both have a canonical form of their own.
    """
    if sql == "JSON":
        return "json"
    if sql == "UUID":
        return "uuid"
    if types.is_boolean(arrow_type):
        return "boolean"
    if (
        types.is_integer(arrow_type)
        or types.is_floating(arrow_type)
        or types.is_decimal(arrow_type)
    ):
        return "number"
    if types.is_temporal(arrow_type) and not types.is_interval(arrow_type):
        return "datetime"
    if types.is_string(arrow_type) or types.is_large_string(arrow_type):
        return "string"
    if (
        types.is_binary(arrow_type)
        or types.is_large_binary(arrow_type)
        or types.is_fixed_size_binary(arrow_type)
    ):
        return "binary"
    if is_nested(arrow_type):
        return "json"
    if types.is_dictionary(arrow_type):
        # A dictionary encodes how the column is stored, not what it holds.
        return category(arrow_type.value_type, sql)
    return "other"


def is_nested(arrow_type: Any) -> bool:
    return bool(
        types.is_list(arrow_type)
        or types.is_large_list(arrow_type)
        or types.is_fixed_size_list(arrow_type)
        or types.is_struct(arrow_type)
        or types.is_map(arrow_type)
    )


def encoder(arrow_type: Any, sql: str | None = None) -> Callable[[Any], str | None]:
    """How one column's values become text, decided once for the column."""
    type_ = column_type(arrow_type, sql)
    if type_.category == "json" and is_nested(arrow_type):
        # A nested value arrives as Python containers. It is serialised here
        # and compacted by the shared renderer, so JSON has one spelling
        # wherever it crosses the boundary (D23).
        def encode_nested(value: Any) -> str | None:
            if value is None:
                return None
            return encode_cell(
                json.dumps(value, separators=(",", ":"), default=plain), type_
            )

        return encode_nested

    if types.is_interval(arrow_type):
        # Arrow hands an interval over as a named tuple, whose repr is the
        # name of a Python class. ISO 8601 is the one spelling of a duration
        # that says what it is without a reader knowing the library.
        def encode_interval(value: Any) -> str | None:
            return None if value is None else _iso_duration(value)

        return encode_interval

    def encode(value: Any) -> str | None:
        return encode_cell(value, type_)

    return encode


def editable_type(arrow_type: Any) -> bool:
    """Whether a value of this type reads back from its canonical text.

    The inverse of `encoder`: a column a person may change in the grid is one
    whose type this module can read as well as render. Intervals and unions
    have no honest canonical spelling to read back — an interval arrives as
    ISO 8601 text nobody here parses — so a column of one stays read-only
    while its neighbours are edited (D551).
    """
    if pa.types.is_dictionary(arrow_type):
        return editable_type(arrow_type.value_type)
    if _is_list(arrow_type) or pa.types.is_fixed_size_list(arrow_type):
        return editable_type(arrow_type.value_field.type)
    if pa.types.is_struct(arrow_type):
        return all(editable_type(field.type) for field in arrow_type)
    if pa.types.is_map(arrow_type):
        return editable_type(arrow_type.key_type) and editable_type(arrow_type.item_type)
    if isinstance(arrow_type, pa.UuidType):
        return True
    return bool(
        pa.types.is_boolean(arrow_type)
        or pa.types.is_integer(arrow_type)
        or pa.types.is_floating(arrow_type)
        or pa.types.is_decimal(arrow_type)
        or pa.types.is_string(arrow_type)
        or pa.types.is_large_string(arrow_type)
        or pa.types.is_binary(arrow_type)
        or pa.types.is_large_binary(arrow_type)
        or pa.types.is_fixed_size_binary(arrow_type)
        or pa.types.is_date(arrow_type)
        or pa.types.is_time(arrow_type)
        or pa.types.is_timestamp(arrow_type)
    )


def read_value(text: str, arrow_type: Any) -> Any:
    """One canonical text read back as a value of its Arrow type.

    Nested values arrive as JSON (what `encoder` wrote), so they are read
    from the parsed document against the nested type — a decimal or a date
    inside a struct is a string in that JSON, because that is what `plain`
    made of it. Raises ValueError for text the type cannot hold; the caller
    names the column and the value.
    """
    if pa.types.is_dictionary(arrow_type):
        return read_value(text, arrow_type.value_type)
    if _is_list(arrow_type) or pa.types.is_fixed_size_list(arrow_type) or pa.types.is_struct(arrow_type) or pa.types.is_map(arrow_type):
        try:
            parsed = json.loads(text)
        except (ValueError, TypeError):
            raise ValueError(text) from None
        return _from_json(parsed, arrow_type)
    return _read_text(text, arrow_type)


def _is_list(arrow_type: Any) -> bool:
    return pa.types.is_list(arrow_type) or pa.types.is_large_list(arrow_type) or getattr(pa.types, "is_list_view", lambda _t: False)(arrow_type)


def _read_text(text: str, arrow_type: Any) -> Any:
    if pa.types.is_boolean(arrow_type):
        lowered = text.strip().lower()
        if lowered in {"true", "t", "1"}:
            return True
        if lowered in {"false", "f", "0"}:
            return False
        raise ValueError(text)
    if pa.types.is_integer(arrow_type):
        if "_" in text:
            raise ValueError(text)
        return _checked_int(int(text.strip()), arrow_type)
    if pa.types.is_floating(arrow_type):
        return float(text.strip())
    if pa.types.is_decimal(arrow_type):
        try:
            decimal = Decimal(text.strip())
        except InvalidOperation:
            raise ValueError(text) from None
        return _quantized_decimal(decimal, arrow_type)
    if pa.types.is_date(arrow_type):
        return date.fromisoformat(text.strip())
    if pa.types.is_time(arrow_type):
        moment = time.fromisoformat(text.strip())
        if moment.tzinfo is not None:
            raise ValueError(text)
        return moment
    if pa.types.is_timestamp(arrow_type):
        return _timestamp(text, arrow_type)
    if pa.types.is_string(arrow_type) or pa.types.is_large_string(arrow_type):
        return text
    if pa.types.is_binary(arrow_type) or pa.types.is_large_binary(arrow_type) or pa.types.is_fixed_size_binary(arrow_type):
        return _binary(text, arrow_type)
    if isinstance(arrow_type, pa.UuidType):
        return uuid.UUID(text.strip())
    raise ValueError(text)


def _from_json(value: Any, arrow_type: Any) -> Any:
    if value is None:
        return None
    if pa.types.is_dictionary(arrow_type):
        return _from_json(value, arrow_type.value_type)
    if _is_list(arrow_type) or pa.types.is_fixed_size_list(arrow_type):
        if not isinstance(value, list):
            raise ValueError(value)
        if pa.types.is_fixed_size_list(arrow_type) and len(value) != arrow_type.list_size:
            raise ValueError(value)
        item_field = arrow_type.value_field
        read: list[Any] = []
        for item in value:
            if item is None:
                if not item_field.nullable:
                    raise ValueError(value)
                read.append(None)
            else:
                read.append(_from_json(item, item_field.type))
        return read
    if pa.types.is_struct(arrow_type):
        if not isinstance(value, dict):
            raise ValueError(value)
        fields = list(arrow_type)
        if set(value) - {field.name for field in fields}:
            raise ValueError(value)
        read_struct: dict[str, Any] = {}
        for field in fields:
            item = value.get(field.name)
            if item is None:
                if not field.nullable:
                    raise ValueError(value)
                read_struct[field.name] = None
            else:
                read_struct[field.name] = _from_json(item, field.type)
        return read_struct
    if pa.types.is_map(arrow_type):
        if not isinstance(value, list):
            raise ValueError(value)
        pairs: list[tuple[Any, Any]] = []
        for pair in value:
            if not isinstance(pair, list) or len(pair) != 2 or pair[0] is None:
                raise ValueError(value)
            pairs.append((_from_json(pair[0], arrow_type.key_type), _from_json(pair[1], arrow_type.item_type)))
        return pairs
    if pa.types.is_boolean(arrow_type):
        if type(value) is not bool:
            raise ValueError(value)
        return value
    if pa.types.is_integer(arrow_type):
        if type(value) is int:
            return _checked_int(value, arrow_type)
        if type(value) is float and value.is_integer():
            return _checked_int(int(value), arrow_type)
        raise ValueError(value)
    if pa.types.is_floating(arrow_type):
        if type(value) not in (int, float):
            raise ValueError(value)
        return float(value)
    if pa.types.is_decimal(arrow_type):
        if type(value) not in (int, float, str):
            raise ValueError(value)
        return _quantized_decimal(Decimal(str(value)), arrow_type)
    if pa.types.is_date(arrow_type) or pa.types.is_time(arrow_type) or pa.types.is_timestamp(arrow_type):
        if type(value) is not str:
            raise ValueError(value)
        return _read_text(value, arrow_type)
    if pa.types.is_string(arrow_type) or pa.types.is_large_string(arrow_type):
        if type(value) is not str:
            raise ValueError(value)
        return value
    if pa.types.is_binary(arrow_type) or pa.types.is_large_binary(arrow_type) or pa.types.is_fixed_size_binary(arrow_type):
        if type(value) is not str:
            raise ValueError(value)
        return _binary(value, arrow_type)
    if isinstance(arrow_type, pa.UuidType):
        if type(value) is not str:
            raise ValueError(value)
        return uuid.UUID(value)
    raise ValueError(value)


def _checked_int(value: int, arrow_type: Any) -> int:
    width = int(arrow_type.bit_width)
    if str(arrow_type).startswith("int"):
        low, high = -(2 ** (width - 1)), 2 ** (width - 1) - 1
    else:
        low, high = 0, 2**width - 1
    if not low <= value <= high:
        raise ValueError(value)
    return value


def _quantized_decimal(value: Decimal, arrow_type: Any) -> Decimal:
    if not value.is_finite():
        raise ValueError(value)
    precision, scale = int(arrow_type.precision), int(arrow_type.scale)
    try:
        exact = value.quantize(Decimal(1).scaleb(-scale))
    except InvalidOperation:
        raise ValueError(value) from None
    if exact != value or len(exact.as_tuple().digits) > precision:
        raise ValueError(value)
    return exact


def _timestamp(text: str, arrow_type: Any) -> datetime:
    stamp = text.strip()
    if stamp.endswith(("Z", "z")):
        stamp = f"{stamp[:-1]}+00:00"
    value = datetime.fromisoformat(stamp)
    # A zone is part of the type, not a courtesy: a naive text for a zoned
    # column and a zoned one for a naive column are both a different value
    # from the one already there (D547's rule, kept).
    if (arrow_type.tz is None) != (value.tzinfo is None):
        raise ValueError(text)
    return value


def _binary(text: str, arrow_type: Any) -> bytes:
    raw = text.strip()
    if not raw.startswith(("0x", "0X")):
        raise ValueError(text)
    data = bytes.fromhex(raw[2:])
    if pa.types.is_fixed_size_binary(arrow_type) and len(data) != arrow_type.byte_width:
        raise ValueError(text)
    return data


def plain(value: Any) -> str:
    """A value inside a nested one that JSON has no spelling for."""
    if isinstance(value, bytes | bytearray):
        return f"0x{bytes(value).hex().upper()}"
    return str(value)


def _iso_duration(value: Any) -> str:
    """`MonthDayNano` as ISO 8601, with the parts that are nought left out."""
    months = int(getattr(value, "months", 0))
    days = int(getattr(value, "days", 0))
    nanoseconds = int(getattr(value, "nanoseconds", 0))
    date_part = f"{months}M" if months else ""
    date_part += f"{days}D" if days else ""
    seconds = nanoseconds / 1_000_000_000
    time_part = f"T{seconds:g}S" if nanoseconds else ""
    return f"P{date_part}{time_part}" if date_part or time_part else "P0D"
