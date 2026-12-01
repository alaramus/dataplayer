"""The types a Spanner column is given here, in each dialect, and literals (D532).

One code per type, the same in both dialects, so the designer and the column
forms say one vocabulary; the SQL each code is written as is the dialect's.
A default is a literal of the column's type, checked by `value_of` and then
written by this module, never an expression from a client (D2c).
"""

import base64
import json
from dataclasses import dataclass
from typing import Any

from app.adapters.relation import ColumnTypeOption, IndexMethodOption
from app.adapters.spanner.sql import Dialect
from app.adapters.spanner.types import SpannerType, parse_type, value_of
from app.adapters.table_design import DesignTypeCategory, DesignTypeOption
from app.core.translation import N_


@dataclass(frozen=True)
class Kind:
    code: str
    title: str
    google: str
    postgres: str
    category: DesignTypeCategory
    # STRING and BYTES take a length, MAX when none is given.
    sized: bool = False
    keyed: bool = True
    array: bool = True


KINDS: dict[str, Kind] = {
    kind.code: kind
    for kind in (
        Kind("int64", N_("Big integer"), "INT64", "bigint", "number"),
        Kind("float64", N_("Floating point"), "FLOAT64", "double precision", "number"),
        Kind("float32", N_("Single precision"), "FLOAT32", "real", "number"),
        Kind("numeric", N_("Decimal"), "NUMERIC", "numeric", "number"),
        Kind("bool", N_("Boolean"), "BOOL", "boolean", "boolean"),
        Kind("string", N_("Text"), "STRING", "character varying", "text", sized=True),
        Kind("bytes", N_("Bytes"), "BYTES", "bytea", "other", sized=True),
        Kind("date", N_("Date"), "DATE", "date", "temporal"),
        Kind("timestamp", N_("Date and time (UTC)"), "TIMESTAMP", "timestamp with time zone", "temporal"),
        Kind("json", N_("JSON"), "JSON", "jsonb", "document", keyed=False),
    )
}


def indexable(found: SpannerType, dialect: Dialect) -> bool:
    """Whether a key or an index may hold a column of this type: not an array,
    not JSON, and not PostgreSQL's `numeric`, which Spanner will not index (checked)."""
    if found.element is not None or found.code == "JSON":
        return False
    return not (dialect.postgres and found.code == "NUMERIC")


def type_sql(kind: Kind, dialect: Dialect, *, length: int | None = None, array: bool = False) -> str:
    if dialect.postgres:
        text = kind.postgres
        if kind.sized and kind.code == "string" and length is not None:
            text = f"character varying({length})"
        return f"{text}[]" if array else text
    text = kind.google
    if kind.sized:
        text += f"({length if length is not None else 'MAX'})"
    return f"ARRAY<{text}>" if array else text


def column_type_options(dialect: Dialect) -> list[ColumnTypeOption]:
    """What a column is added as or changed to: each type, and an array of the common ones."""
    found = [ColumnTypeOption(code=kind.code, title=kind.title, sql=type_sql(kind, dialect)) for kind in KINDS.values()]
    for code in ("string", "int64", "float64"):
        kind = KINDS[code]
        found.append(
            ColumnTypeOption(code=f"array_{code}", title=_ARRAY_TITLES[code], sql=type_sql(kind, dialect, array=True))
        )
    return found


_ARRAY_TITLES = {
    "string": N_("Array of text"),
    "int64": N_("Array of big integers"),
    "float64": N_("Array of floating point numbers"),
}


def option_sql(code: str, dialect: Dialect) -> str | None:
    if code.startswith("array_"):
        kind = KINDS.get(code.removeprefix("array_"))
        return None if kind is None else type_sql(kind, dialect, array=True)
    kind = KINDS.get(code)
    return None if kind is None else type_sql(kind, dialect)


def design_types() -> list[DesignTypeOption]:
    return [
        DesignTypeOption(
            code=kind.code,
            title=kind.title,
            sql=kind.google,
            parameters=["length"] if kind.sized else [],
            array_supported=kind.array,
            category=kind.category,
        )
        for kind in KINDS.values()
    ]


def index_methods(dialect: Dialect) -> list[IndexMethodOption]:
    methods = [
        IndexMethodOption(code="index", title=N_("Index"), sql="", unique_supported=True, multi_column_supported=True)
    ]
    if not dialect.postgres:
        methods.append(
            IndexMethodOption(
                code="null_filtered",
                title=N_("Index leaving out rows with an empty column"),
                sql="NULL_FILTERED",
                unique_supported=True,
                multi_column_supported=True,
            )
        )
    return methods


def _google_string(text: str) -> str:
    return "'" + text.replace("\\", "\\\\").replace("'", "\\'").replace("\n", "\\n") + "'"


def _postgres_string(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def literal(found: SpannerType, text: str, dialect: Dialect) -> str:
    """A value as a literal of its column's type. Raises ValueError for what it cannot hold."""
    if found.element is not None:
        raise ValueError
    value: Any = value_of(found, text)
    if value == "spanner.commit_timestamp()":
        raise ValueError
    code = found.code
    if dialect.postgres:
        quoted = _postgres_string
        if code == "INT64":
            return str(value)
        if code in ("FLOAT64", "FLOAT32"):
            return f"{quoted(str(value))}::{'float8' if code == 'FLOAT64' else 'float4'}"
        if code == "NUMERIC":
            return f"{quoted(str(value))}::numeric"
        if code == "BOOL":
            return "true" if value else "false"
        if code == "BYTES":
            return f"{quoted(chr(92) + 'x' + base64.b64decode(value).hex())}::bytea"
        if code == "DATE":
            return f"{quoted(value)}::date"
        if code == "TIMESTAMP":
            return f"{quoted(value)}::timestamptz"
        if code == "JSON":
            return f"{quoted(json.dumps(json.loads(value)))}::jsonb"
        if code == "STRING":
            return quoted(value)
        raise ValueError
    quoted = _google_string
    if code == "INT64":
        return str(value)
    if code in ("FLOAT64", "FLOAT32"):
        return f"CAST({quoted(str(value))} AS {code})"
    if code == "NUMERIC":
        return f"NUMERIC {quoted(str(value))}"
    if code == "BOOL":
        return "TRUE" if value else "FALSE"
    if code == "BYTES":
        return "b'" + "".join(f"\\x{byte:02x}" for byte in base64.b64decode(value)) + "'"
    if code == "DATE":
        return f"DATE {quoted(value)}"
    if code == "TIMESTAMP":
        return f"TIMESTAMP {quoted(value)}"
    if code == "JSON":
        return f"JSON {quoted(json.dumps(json.loads(value)))}"
    if code == "STRING":
        return quoted(value)
    raise ValueError


def parse_option(code: str, dialect: Dialect) -> SpannerType | None:
    sql = option_sql(code, dialect)
    return None if sql is None else parse_type(sql, postgres=dialect.postgres)
